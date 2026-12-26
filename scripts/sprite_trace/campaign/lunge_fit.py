"""Fit supporting hands and sword contact using synchronized attack views."""

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import align, unit
from repair_mounted import _dimensions, _hand, _put, blade


def repair(bank, action, actor, tracks):
    if bank not in ("Guisbourne", "Sherif", "sherif"):
        return
    # Extra torso pitch in radians at contact, selected against the outer
    # contours in all sixteen directions. Left attacks have a free hand.
    two_handed = True
    if action == "ExecutingSword":
        pitch = (
            {1: 0, 2: 0, 3: 0, 4: 0, 5: 0.8, 6: 0.4}
            if bank == "Guisbourne"
            else {3: 0, 4: 0, 5: 0.4, 6: 0.8, 7: 0.8}
        )
    elif action == "StrikingRightSword":
        pitch = {6: 0.6}
    elif action in (
        "StrikingLeftSword",
        "StrikingRoundLeftSword",
        "StrikingSemiroundLeftSword",
    ):
        pitch = {1: 0.2}
        two_handed = False
    else:
        return
    bind, h, px = _dimensions(actor, bank)
    for k, angle in pitch.items():
        # Motion trails break the usual line fit in the two windups.
        # These endpoints are in native pixels relative to the foot anchor.
        if bank == "Guisbourne" and action == "ExecutingSword" and k == 3:
            row = np.array([0, 49, -16, 0, 38, -35])
        elif bank != "Guisbourne" and action == "ExecutingSword" and k == 5:
            row = np.array([11, 23, 5, 21, 6, 6])
        else:
            row = blade(bank, action, k)
            if row is None or row[6] < 6 or not 10 < row[7] < 25:
                continue
        if angle:
            m = actor.transforms({key: v[k] for key, v in tracks.items()})
            rot = Rotation.from_euler("x", angle).as_matrix()
            hips = m[actor.names["Hips"], :3, :3]
            chest = m[actor.names["Spine02"], :3, :3]
            tracks["Spine02", "rotation"][k] = Rotation.from_matrix(
                np.linalg.solve(hips, rot @ chest)
            ).as_quat()
        m = actor.transforms({key: v[k] for key, v in tracks.items()})
        axis = unit(row[3:6] - row[:3])
        target = (row[:3] - 4 * axis) / px
        grip = _hand(actor, bind, m, h, tracks, k, "Right", target)
        aim = unit(0.25 * axis + 0.75 * unit(row[3:6] / px - grip))
        _put(tracks, k, "Sword", grip, align([0, 1, 0], aim))
        support = grip - 0.052 * h * aim if two_handed else np.array([17, 26, -6]) / px
        _hand(actor, bind, m, h, tracks, k, "Left", support)
