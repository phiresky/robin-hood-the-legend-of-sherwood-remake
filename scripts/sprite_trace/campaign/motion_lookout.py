"""Match the lookout pivot, reach and gear on both sides of the hold."""

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import unit
from lean_out import IN, LOOK, OUT
from refine_guards import hull, refine
from repair_guards import set_arm
from repair_mounted import _dimensions, _put
from revisit_nobles import _body


def select(bank, actions):
    enabled = bank in ("Scatlock", "Sherif", "sherif", "Guisbourne")
    return actions & {IN, OUT, LOOK} if enabled else set(), repair, ()


def repair(bank, clip, actor, tracks, original):
    bind, h, px = _dimensions(actor, bank)
    axe = bank == "Scatlock"
    sign = -1 if axe else 1
    for i in range(len(clip.extras["frames"])):
        step = 3 if clip.name == LOOK else i if clip.name == IN else 3 - i
        yaw = sign * (0.1, 0.83, 1.43, 1.43)[step]
        depth = (3, 7, 10, 10)[step]
        pose = (29, 0.1, 0.0, (5, 0), (5, 0))
        _body(actor, tracks, i, bind, px, pose)
        tracks["Hips", "translation"][i] += np.array([0, 0, depth]) * 100 / px
        for bone, turn in (
            ("Hips", Rotation.from_euler("y", yaw)),
            ("Spine02", Rotation.from_euler("x", 0.2 * step)),
            ("neck", Rotation.from_euler("yx", [-yaw, 0.06])),
        ):
            q = tracks[bone, "rotation"][i]
            q[:] = (turn * Rotation.from_quat(q)).as_quat()
        m = actor.transforms({key: v[i] for key, v in tracks.items()})
        raised = "Left" if axe else "Right"
        low = "Right" if axe else "Left"
        eyes = [(-9, 33, 5), (-7, 40, 18), (-2, 46, 25), (-2, 47, 24)][step]
        set_arm(
            actor,
            tracks,
            i,
            m,
            bind,
            h,
            raised,
            np.array([eyes[0] * sign, *eyes[1:]]) / px,
        )
        if axe:
            # Keep the unused shield stationary through the turn.
            if ("Shield", "scale") in tracks and not tracks["Shield", "scale"][i].any():
                tracks["Shield", "translation"][i] = 0
                tracks["Shield", "rotation"][i] = [0, 0, 0, 1]
            tip = np.array(
                [(-19, 28, 12), (-22, 25, 5), (-15, 26, -4), (-15, 26, -4)][step]
            )
            axis = unit(
                np.array([(-1, 0, 0.4), (-1, 0, -0.2), (-1, 0, 0), (-1, 0, 0)][step])
            )
            edge = np.array([0, 1, 0])
            _put(
                tracks,
                i,
                "Axe",
                (tip - 21 * axis) / px,
                np.stack([edge, axis, np.cross(edge, axis)], 1),
            )
            wrist = tip - 14 * axis
        else:
            wrist = np.array([(8, 31, 3), (7, 32, 1), (3, 31, 1), (3, 31, 1)][step])
            origin = np.array([(7, 31, 5), (7, 31, 6), (5, 30, 7), (5, 30, 7)][step])
            q = Rotation.from_euler("x", (1.1, 0.78, 0.32, 0.32)[step]).as_matrix()
            _put(tracks, i, "Scabbard", origin / px, q)
            _put(
                tracks,
                i,
                "Sword",
                (origin + 4 * q[:, 1]) / px,
                q @ np.diag([-1, -1, 1]),
            )
        set_arm(actor, tracks, i, m, bind, h, low, wrist / px)
        # The first and last hold keys share the transition measurements.
        # Preserve small changes from the interior frames of the hold.
        target = (
            hull(bank, LOOK, i)
            if clip.name == LOOK and 0 < i < 5
            else hull(bank, IN, step)
        )
        if target is not None:
            refine(actor, tracks, i, px, target, False, False, preserve_hands=True)
