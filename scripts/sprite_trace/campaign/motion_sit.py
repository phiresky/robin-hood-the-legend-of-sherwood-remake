"""Reconcile shared kneeling keys and follow the archer's back through a roll."""

import numpy as np
from scipy.spatial.transform import Rotation

from motion_robin import _cloud, _register
from refine_guards import setup
from repair_cast import tracks_for
from repair_mounted import _dimensions
from repair_ranged import _arm, _bow, basis
from revisit_ranged import legs

DOWN = "TransitionWaitingUprightSitting"
UP = "TransitionSittingWaitingUpright"
LADDER = "TransitionClimbingLadderUpWaitingCrouched"
RISE = "StandingUp"
ROLL = "Rolling"
SIT = "Sitting"
REST = "WaitingUpright"

# Slung bow center in native pixels, limb axis and forward axis from
# the thin contour of the curved stave across all sixteen facings.
_SEAT = (
    None,
    ((0, 38, -6), (58, 81, 10), (-7, 17, -98)),
    ((-2, 35, 1), (57, 70, 42), (-37, 68, -63)),
    ((-1, 29, -3), (55, 71, 44), (-29, 65, -70)),
    ((1, 22, -5), (67, 68, 29), (-16, 51, -84)),
    ((-1, 18, -6), (71, 70, 3), (-34, 38, -86)),
)
_RISE = (
    None,
    ((-7, 10, -16), (65, 55, -52), (-37, -37, -85)),
    ((-1, 16, -16), (69, 59, -43), (-51, -4, -86)),
    ((-2, 30, -3), (65, 75, 10), (-48, 52, -71)),
    ((2, 30, 4), (73, 43, 54), (-18, 88, -45)),
    ((-2, 30, 6), (47, 45, 76), (-54, 83, -15)),
)
_ROLL = (
    ((-2, 15, -15), (71, 70, -2), (-20, 17, -96)),
    ((-2, 0, -10), (83, -6, -56), (-11, -99, -7)),
    ((-6, 8, 14), (87, -41, 27), (-41, -31, 86)),
    ((-3, 21, 17), (80, -29, 52), (-17, 72, 67)),
)


def select(bank, actions):
    targets = {UP, DOWN, RISE, ROLL, SIT} if bank.startswith("Archer") else set()
    return actions & targets, repair, (REST, LADDER, DOWN, SIT, RISE)


def repair(bank, clip, actor, tracks, original):
    bind, h, px = _dimensions(actor, bank)
    data = setup(actor)
    source = {c.name: c for c in actor.a.animations}
    spine = actor.names["Spine02"]
    rest = tracks_for(actor, source[REST])
    upright = actor.transforms({a: v[0] for a, v in rest.items()})[spine]
    roll = _roll(actor, tracks, h, bind) if clip.name == ROLL else {}
    for i in range(len(clip.extras["frames"])):
        # The source reuses the same six directional pose sets for sitting
        # and rising. The last two standing keys also match the kneel.
        name, k = clip.name, i
        if name == UP:
            name, k = DOWN, 5 - i
        if name == SIT:
            name, k = DOWN, 5
        if name == RISE and k >= 6:
            name, k = DOWN, 8 - k
        if name == DOWN:
            ref, j = [
                (REST, 0),
                (LADDER, 6),
                (LADDER, 5),
                (RISE, 3),
                (SIT, 0),
                (SIT, 0),
            ][k]
            pose = _SEAT[k]
        elif name == RISE:
            ref, j = name, k
            pose = _RISE[k]
        else:
            ref, j = name, k
            pose = _ROLL[k]
        base = roll if name == ROLL else tracks_for(actor, source[ref])
        for key in tracks.keys() & base.keys():
            tracks[key][i] = base[key][j]
        if ref == REST:
            continue

        def world(i=i):
            return actor.transforms({a: v[i] for a, v in tracks.items()})

        if name == DOWN and k in (3, 4, 5):
            hip = [(0, 12, -2), (0, 7, -1), (0, 6, 0)][k - 3]
            tracks["Hips", "translation"][i] = 100 * np.array(hip) / 32
            m = world()
            left = [(10, 23, 21), (11, 4, 8), (3, 15, 12)][k - 3]
            right = [(-12, 3, 3), (-10, 2, 6), (-10, 2, 5)][k - 3]
            _arm(actor, tracks, m, bind, h, i, "Right", np.array(right) / 32)
            _arm(actor, tracks, m, bind, h, i, "Left", np.array(left) / 32)
            feet = [
                ((6, 5, 11), (-6, 5, 3)),
                ((6, 4, 21), (-6, 4, 16)),
                ((5, 4, 19), (-6, 4, 21)),
            ][k - 3]
            legs(actor, tracks, i, m, [(feet[0], [0.1, 1, 1]), (feet[1], [-0.1, 1, 1])])
        body, _ = _cloud("Archer00", source[name].extras["actionId"], k)
        _register(actor, tracks, i, body, data, px, name == ROLL)
        shift = world()[spine] @ np.linalg.inv(upright)
        p = tracks["Quiver", "translation"][i]
        q = tracks["Quiver", "rotation"][i]
        p[:] = shift[:3, :3] @ rest["Quiver", "translation"][0] + shift[:3, 3]
        q[:] = (
            Rotation.from_matrix(shift[:3, :3])
            * Rotation.from_quat(rest["Quiver", "rotation"][0])
        ).as_quat()
        if pose is not None:
            center, up, front = pose
            axes = basis(up, front)
            grip = np.array(center) / 32
            if name == ROLL:
                # The back rolls over the quiver. Keep its axis parallel to
                # the spine while the sling slides along the wearer's back.
                p[:] = 0.5 * (p + grip - axes[:, 2] * 0.16)
                p[1] = max(p[1], 0.13)
            _bow(tracks, i, 1.78, grip, axes, None)


def _roll(actor, tracks, h, bind):
    # The archer tucks both palms against his shins for the four
    # frames of the backward roll.
    t = {a: v.copy() for a, v in tracks.items()}
    t["Hips", "translation"][0] = 100 * np.array([0, 5, 0]) / 32
    m = actor.transforms({a: v[0] for a, v in t.items()})
    legs(actor, t, 0, m, [([2, 5, 11], [0, 1, 1]), ([-2, 5, 11], [0, 1, 1])])
    for side, sign in [("Left", 1), ("Right", -1)]:
        _arm(actor, t, m, bind, h, 0, side, np.array([4 * sign, 15, 8]) / 32)
    for i, (angle, y, z) in enumerate(
        [(0, 5, 0), (-90, 11, 8), (-180, 18, 0), (-246, 11, -7)]
    ):
        for v in t.values():
            v[i] = v[0]
        rot = t["Hips", "rotation"][i]
        rot[:] = (
            Rotation.from_euler("x", angle, degrees=True) * Rotation.from_quat(rot)
        ).as_quat()
        t["Hips", "translation"][i] = 100 * np.array([0, y, z]) / 32
    return t
