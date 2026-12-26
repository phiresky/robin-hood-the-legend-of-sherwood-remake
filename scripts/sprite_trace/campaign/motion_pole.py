"""Trace the change of grip when a sentry lowers the polearm or sits."""

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import align
from refine_guards import hull, refine
from repair_cast import tracks_for
from repair_guards import observations, set_arm
from repair_mounted import _dimensions
from revisit_nobles import _body

READY = "WaitingAlerted"
ENTER = "TransitionWaitingUprightWaitingAlerted"
LEAVE = "TransitionWaitingAlertedWaitingUpright"
SIT = "TransitionWaitingUprightSitting"
RISE = "TransitionSittingWaitingUpright"
SEAT = "Sitting"


def select(bank, actions):
    enabled = bank.startswith(("Guard A", "Guard B"))
    names = {READY, ENTER, LEAVE, SIT, RISE, SEAT}
    return names & actions if enabled else set(), repair, ("WaitingUpright",)


def repair(bank, clip, actor, tracks, original):
    large = bank.startswith("Guard A")
    ref = bank[:-2] + "00"
    name = clip.name
    idle = tracks_for(
        actor, next(c for c in actor.a.animations if c.name == "WaitingUpright")
    )
    bind, h, px = _dimensions(actor, bank)
    seat = name in (SIT, RISE, SEAT)
    for i in range(len(clip.extras["frames"])):
        # Sitting and rising use the same poses in reverse. The return
        # from alert has a longer upright follow-through than the entry.
        if seat:
            k = 4 if name == SEAT else i if name == SIT else 4 - i
        else:
            k = (
                5
                if name == READY
                else i
                if name == ENTER
                else (5, 5, 4, 0, 0, 0, 0, 0, 0, 0)[i]
            )
        for key in tracks.keys() & idle.keys():
            tracks[key][i] = idle[key][0]
        if k == 0 and (name != LEAVE or i == 9):
            continue
        if seat:
            # One boot comes up to the ledge. The back remains upright
            # and the pole butt stays near the floor even when occluded.
            pose = (
                31 - 0.55 * k,
                0.1,
                0.0,
                (5 + 2 * k, -1 + 0.8 * k),
                (5, 3 + 1.6 * k),
            )
            _body(actor, tracks, i, bind, px, pose)
            tracks["Hips", "translation"][i] += (
                np.array([0.5 * k, 0, -2.8 * k]) * 100 / px
            )
        elif k >= 4:
            _body(
                actor,
                tracks,
                i,
                bind,
                px,
                (
                    29 if k == 4 else 26,
                    0.27 if k == 4 else 0.61,
                    -0.77,
                    (5, -3),
                    (5, 9),
                ),
            )
        center, axis, _, _ = observations(ref, name)[i]
        if seat:
            center = np.array([center[0], 38 if large else 29, center[2]])
        if (axis[2] if not seat and k == 5 else axis[1]) < 0:
            axis = -axis
        q = Rotation.from_matrix(align([0, 1, 0], axis))
        if large:
            q *= Rotation.from_euler("y", 90, degrees=True)
        tracks["Pole", "rotation"][i] = q.as_quat()
        tracks["Pole", "translation"][i] = (center - 5 * axis) / px
        M = actor.transforms({key: v[i] for key, v in tracks.items()})
        if not seat and k >= 4:
            goals = {"Right": center - 14 * axis, "Left": center + 2 * axis}
        else:
            side = "Right" if large else "Left"
            slot = (5 if large else 12) - (k if seat else 0)
            goals = {side: center + slot * axis}
            if seat:
                goals["Left" if large else "Right"] = np.array(
                    [9 if large else -9, 30, 1 - 1.6 * k]
                )
        for side, goal in goals.items():
            set_arm(actor, tracks, i, M, bind, h, side, goal / px)
        target = hull(ref, name, i)
        if target is not None:
            refine(
                actor, tracks, i, px, target, False, False, preserve_hands=seat or k < 4
            )
