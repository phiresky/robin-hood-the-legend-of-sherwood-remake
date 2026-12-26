"""Use the archer's braking strides and trace the bow through his punch."""

import numpy as np
from scipy.spatial.transform import Rotation

from refine_guards import hull, refine
from repair_cast import tracks_for
from repair_mounted import _dimensions
from repair_ranged import _arm, _bow, basis
from revisit_ranged import legs

# Left grip, limb and front axes from the curved silhouette in 16 views.
# Right fist landmarks come from opposing pairs of side and front views.
_HIT = (
    ((-5.9, 29, 11.1), (-73, 68, 6), (-55, -64, 53), (-10, 35, 3)),
    ((-7.9, 29.9, 9.9), (-57, 82, -1), (-61, -41, 67), (-10, 34, -5)),
    ((-10.2, 33.6, 8.7), (-32, 93, -19), (-75, -13, 64), (-10, 33, -8)),
    ((14.6, 23.5, -2.5), (44, 77, 46), (89, -44, -12), (0, 39, 31)),
    ((16.7, 24.3, 6.4), (3, 75, 66), (80, -41, 43), (-6, 36, 22)),
    ((12.6, 26.8, 12.3), (-43, 70, 57), (58, -26, 77), (-7, 40, 6)),
    ((10.9, 25.3, 10.6), (-47, 54, 70), (40, -57, 72), (-8, 34, 7)),
)


def select(bank, actions):
    names = {"Hitting", "FallingInHole"} if bank.startswith("Archer") else set()
    return actions & names, repair, ("TransitionCharging",)


def repair(bank, clip, actor, tracks, original):
    if clip.name == "FallingInHole":
        # Every facing uses the same five sprites and anchors as the
        # start of the charge. Keep this clip's own timing and travel.
        charge = next(c for c in actor.a.animations if c.name == "TransitionCharging")
        source = tracks_for(actor, charge)
        for key, track in tracks.items():
            track[:5] = source[key][:5]
        return

    bind, h, px = _dimensions(actor, bank)
    spine = actor.names["Spine02"]
    for i, k in enumerate((0, 1, 2, 3, 3, 4, 5, 6)):
        if i == 4:
            for track in tracks.values():
                track[i] = track[i - 1]
            continue

        def world(i=i):
            return actor.transforms({a: v[i] for a, v in tracks.items()})

        # The punch holds at full extension for two frames. The prior
        # motion had reached extension only on the latter frame.
        if i == 3:
            for track in tracks.values():
                track[i] = track[i + 1]
        m = world()
        before = m[spine]
        if k in (3, 4):
            legs(
                actor,
                tracks,
                i,
                m,
                [([6, 5, 8], [0.2, 0, 1]), ([-9, 6, -10], [-0.2, 0, 1])],
            )
        left, up, front, right = _HIT[k]
        pos = _arm(actor, tracks, m, bind, h, i, "Left", np.array(left) / 32)
        _arm(actor, tracks, m, bind, h, i, "Right", np.array(right) / 32)
        _bow(tracks, i, 1.78, pos, basis(up, front), None)
        target = hull("Archer00", "Hitting", i)
        if target is not None:
            refine(actor, tracks, i, px, target, False, False, preserve_hands=True)
        if k in (2, 3):
            # Share axial roll between windup and impact. Counter-rotate
            # the elbow around the humerus so the fist stays on target.
            upper = tracks["RightArm", "rotation"][i]
            lower = tracks["RightForeArm", "rotation"][i]
            turn = Rotation.from_euler("y", 30 if k == 2 else -45, degrees=True)
            upper[:] = (Rotation.from_quat(upper) * turn).as_quat()
            lower[:] = (turn.inv() * Rotation.from_quat(lower)).as_quat()
        shift = world()[spine] @ np.linalg.inv(before)
        p = tracks["Quiver", "translation"][i]
        q = tracks["Quiver", "rotation"][i]
        p[:] = shift[:3, :3] @ p + shift[:3, 3]
        q[:] = (Rotation.from_matrix(shift[:3, :3]) * Rotation.from_quat(q)).as_quat()
