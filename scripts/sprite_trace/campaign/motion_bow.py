"""Reconcile repeated archer poses and carry the arrow from quiver to string."""

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import align
from refine_guards import hull, refine
from refine_ranged import _grasp, _stance
from repair_cast import tracks_for
from repair_mounted import _dimensions
from repair_ranged import _arm, _bow, _fits, _put

CHARGE = "TransitionCharging"
READY = "WaitingSword"
RUN = "TransitionRunningAlertedWaitingAlerted"
SWEEP = "StrikingLeftSmalltalk"
THREAT = "TransitionWaitingSwordMenacing"
END = "TransitionMenacingWaitingSword"
EQUIP = "TransitionEquipBow"
STOW = "TransitionUnequipBow"
LOAD = "TransitionLoadingBow"
UNLOAD = "TransitionUnloadBow"
AIM = "AimingWithBow"


def select(bank, actions):
    only = {CHARGE, THREAT, END, "Menacing", EQUIP, STOW, LOAD, UNLOAD}
    return (
        only & actions if bank.startswith("Archer") else set(),
        repair,
        (RUN, READY, SWEEP, THREAT, LOAD, EQUIP, AIM),
    )


def sample(name, i):
    # The charge starts with the same five braking strides as the alert
    # run and finishes with a left sweep. Unloading omits two draw poses.
    if name == CHARGE:
        if i < 5:
            return RUN, i
        return (READY, 0) if i == 5 else (SWEEP, (1, 2, 3, 5)[i - 6])
    if name == END:
        return THREAT, 2 - i
    if name == "Menacing":
        return THREAT, 2
    if name == STOW:
        return EQUIP, 4 - i
    if name == UNLOAD:
        return LOAD, (6, 3, 2, 1, 0)[i]
    return name, i


def repair(bank, clip, actor, tracks, original):
    bind, h, px = _dimensions(actor, bank)
    source = {c.name: c for c in actor.a.animations}
    for i in range(len(clip.extras["frames"])):
        name, k = sample(clip.name, i)
        if name == THREAT and k == 0:
            name = READY
        if name == EQUIP and k == 4:
            name, k = LOAD, 0
        if name == LOAD and k == 6:
            name, k = AIM, 0
        current = tracks_for(actor, source[name])
        for key in tracks.keys() & current.keys():
            tracks[key][i] = current[key][k]
        if name in (READY, AIM):
            continue

        m = actor.transforms({a: v[i] for a, v in tracks.items()})
        if name == THREAT:
            m = _stance(
                actor,
                tracks,
                i,
                m,
                np.array([0, 41 if k == 1 else 36, 13 if k == 1 else 17]) / 32,
            )
        row = _fits()["Archer03"][name][k]
        pos = np.array(row[:3]) / 32
        axes = Rotation.from_rotvec(row[3:6]).as_matrix()
        draw = None
        if name in (SWEEP, THREAT):
            # Two hands brace the curved limbs. Solve one shared center
            # within reach of both arms instead of clipping each wrist.
            if axes[0, 1] < 0:
                axes = axes @ np.diag([-1, -1, 1])
            grips = {
                "Left": 0.17 * axes[:, 1] - 0.018 * axes[:, 2],
                "Right": -0.17 * axes[:, 1] - 0.018 * axes[:, 2],
            }
            if name == THREAT and k == 2:
                # The archer pushes the bow out by the near limb. Neither
                # hand reaches the center of the stave on this low thrust.
                grips = {
                    "Left": 0.49 * axes[:, 1] - 0.14 * axes[:, 2],
                    "Right": 0.19 * axes[:, 1] - 0.021 * axes[:, 2],
                }
                m = _stance(actor, tracks, i, m, np.array([5, 33, 18]) / 32)
            for _ in range(6):
                for side, offset in grips.items():
                    pos = _grasp(actor, m, side, pos + offset) - offset
            for side, offset in grips.items():
                _arm(actor, tracks, m, bind, h, i, side, pos + offset)
        elif name in (EQUIP, LOAD):
            if axes[0, 1] > 0:
                axes = axes @ np.diag([-1, -1, 1])
            pos = _arm(actor, tracks, m, bind, h, i, "Left", pos)
            if name == LOAD:
                target = [
                    (-8, 43, -5),
                    (-1, 53, -5),
                    (-1, 59, -5),
                    (-7, 48, 4),
                    (-6, 36, 9),
                    (-5, 39, 7),
                ][k]
                hand = _arm(
                    actor, tracks, m, bind, h, i, "Right", np.array(target) / 32, k < 4
                )
                if k >= 4:
                    draw = hand
                elif k > 0:
                    # Rotate the shaft over his head before nocking.
                    axis = np.array(
                        [[0, -1, 0.2], [0, -1, 0.12], [0.2, -0.7, 1]][k - 1]
                    )
                    if k == 3:
                        hand = hand - 0.41 * axis / np.linalg.norm(axis)
                    _put(tracks, i, "Arrow", hand, align([0, 1, 0], axis))
                    tracks["Arrow", "scale"][i] = [1, 0.39, 1]
        if name == RUN:
            # Follow the same limb of the symmetric bow from the run into
            # the swing, avoiding a half turn in the final braking stride.
            axes = Rotation.from_quat(
                tracks["Bow", "rotation"][i]
            ).as_matrix() @ np.diag([-1, -1, 1])
            pos = tracks["Bow", "translation"][i]
        _bow(tracks, i, 1.78, pos, axes, draw)
        target = hull("Archer00", name, k)
        if target is not None:
            refine(actor, tracks, i, px, target, False, False, preserve_hands=True)
