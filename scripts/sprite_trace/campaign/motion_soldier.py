"""Reconstruct the two-handed guard stance and the one-handed lunge."""

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import align, unit
from refine_guards import hull, refine
from refine_soldiers import world
from repair_mounted import _dimensions, _hand
from repair_soldiers import trace

# Ankle centers in source pixels from low slices of the sixteen-view hull.
_WALK = [
    ((-6, 5, -10), (5, 5, 5)),
    ((-6, 5, -12), (5, 6, 7)),
    ((-6, 5, -15), (6, 6, 9)),
    ((-6, 6, -16), (6, 5, 8)),
    ((-6, 7, -14), (6, 5, 6)),
]
_SIDE = [
    ((-6, 5, -10), (5, 5, 5)),
    ((-8, 7, -9), (8, 5, 6)),
    ((-11, 6, -9), (11, 5, 6)),
    ((-13, 5, -9), (12, 5, 5)),
    ((-13, 5, -10), (11, 7, 5)),
    ((-10, 5, -10), (8, 7, 5)),
]
_STRIKE = [
    _WALK[0],
    ((-7, 5, -10), (5, 5, 5)),
    ((-7, 5, -9), (5, 6, 7)),
    ((-7, 5, -8), (6, 6, 10)),
    ((-7, 6, -4), (6, 5, 11)),
    ((-7, 6, -4), (6, 5, 11)),
    ((-7, 5, -8), (6, 5, 10)),
]
_STEPS = {
    "WaitingSword": [_WALK[0]] * 6,
    "WalkingSword": _WALK,
    "WalkingBackwardsSword": _WALK[::-1],
    "StrafingRightSword": _SIDE,
    "StrafingLeftSword": _SIDE[::-1],
    "StrikingStraightStrongSword": _STRIKE,
}


def select(bank, actions):
    return (
        actions.intersection(_STEPS) if bank.startswith("Soldier B") else set(),
        repair,
        (),
    )


def _legs(a, t, k, bind, px, ankles):
    m = world(a, t, k)
    for side, ankle, sign in zip(("Right", "Left"), ankles, (-1, 1), strict=True):
        thigh, shin, foot = [a.names[side + x] for x in ("UpLeg", "Leg", "Foot")]
        upper = bind[shin, :3, 3] - bind[thigh, :3, 3]
        lower = bind[foot, :3, 3] - bind[shin, :3, 3]
        d = np.asarray(ankle) - m[thigh, :3, 3] * px
        axis = unit(d)
        pole = np.array([0.25 * sign, 0, 1.0])
        bend = unit(pole - axis * (axis @ pole))
        l1, l2 = np.linalg.norm(upper) * px, np.linalg.norm(lower) * px
        reach = min(l1 + l2 - 0.05, np.linalg.norm(d))
        along = (l1 * l1 - l2 * l2 + reach * reach) / (2 * reach)
        knee = axis * along + bend * np.sqrt(max(0, l1 * l1 - along * along))
        u = align(upper, knee) @ bind[thigh, :3, :3]
        v = align(lower, axis * reach - knee) @ bind[shin, :3, :3]
        hip = m[a.names["Hips"], :3, :3]
        for name, parent, rot in (
            ("UpLeg", hip, u),
            ("Leg", u, v),
            ("Foot", v, bind[foot, :3, :3]),
        ):
            t[side + name, "rotation"][k] = Rotation.from_matrix(
                np.linalg.solve(parent, rot)
            ).as_quat()


def repair(bank, clip, actor, tracks, original):
    bind, h, px = _dimensions(actor, bank)
    steps = _STEPS[clip.name]
    for k, (ankles, row) in enumerate(
        zip(steps, trace("Soldier B", clip.name), strict=True)
    ):
        if row is None:
            continue
        if steps is _STRIKE:
            # At full extension the right shoulder comes around in front,
            # while the left hand falls back clear of the sweeping blade.
            turn = (0, 0, -0.45, 0.05, 1.15, 1.15, 0.55)[k]
            for joint, angle in (("Spine02", turn), ("neck", -0.65 * turn)):
                q = tracks[joint, "rotation"][k]
                q[:] = (
                    Rotation.from_quat(q) * Rotation.from_euler("y", angle)
                ).as_quat()
        _legs(actor, tracks, k, bind, px, ankles)
        m = world(actor, tracks, k)
        axis = unit(row[3:])
        target = row[:3]
        single = steps is _STRIKE and k > 0
        if single:
            _hand(
                actor,
                bind,
                m,
                h,
                tracks,
                k,
                "Left",
                np.array(
                    [
                        [12, 31, 9],
                        [17, 32, 20],
                        [18, 26, 10],
                        [15, 26, -6],
                        [15, 26, -6],
                        [13, 26, 1],
                    ][k - 1]
                )
                / px,
            )
            grip = _hand(actor, bind, m, h, tracks, k, "Right", target / px) * px
        else:
            grip = target.copy()
            for side, sign in (("Left", 1), ("Right", -1)):
                off = sign * 2.15 * axis
                grip = (
                    _hand(actor, bind, m, h, tracks, k, side, (grip + off) / px) * px
                    - off
                )
        tracks["Sword", "translation"][k] = grip / px
        tracks["Sword", "rotation"][k] = Rotation.from_matrix(
            align([0, 1, 0], axis)
        ).as_quat()
        target = hull("Soldier B00", clip.name, k)
        if target is not None:
            refine(actor, tracks, k, px, target, False, False, preserve_hands=True)
