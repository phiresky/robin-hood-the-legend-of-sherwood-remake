"""Fit unconscious passengers in the carrier's reference frame."""

import numpy as np
from scipy.spatial.transform import Rotation

from arsenal import basis
from batches import height
from motion_robin import _cloud, _register
from refine_guards import setup
from repair_cast import tracks_for
from repair_mounted import _put
from repair_robin import _pose, _reach, _unit
from revisit_guards import CARRY, DROP, LIFT
from revisit_ranged import legs

PHASES = {LIFT: (0, 1, 2), CARRY: (2,), DROP: (2, 1, 0)}


def select(bank, actions):
    supported = bank.startswith(("Archer", "Soldier A")) or bank in (
        "Scatlock",
        "MerryManA",
        "WillScarlet",
        "RobinHood",
        "Sherif",
        "sherif",
    )
    return set(PHASES) & actions if supported else set(), repair, ()


def repair(bank, clip, actor, tracks, original):
    if not hasattr(actor, "lift_tracks"):
        lift = next(c for c in actor.a.animations if c.name == LIFT)
        actor.lift_tracks = solve(bank, actor, lift)
    for key, v in actor.lift_tracks.items():
        phases = PHASES[clip.name]
        tracks[key] = v[[*phases, phases[-1]]].copy()


def solve(bank, actor, clip):
    tracks = {key: v.copy() for key, v in tracks_for(actor, clip).items()}
    px = height(bank) / np.ptp(actor.skin(actor.transforms())[:, 1])
    data = setup(actor)
    for k in range(3):
        body, line = _cloud(bank, clip.extras["actionId"], k)
        _register(actor, tracks, k, body, data, px, True)
        M = actor.transforms({key: v[k] for key, v in tracks.items()})
        world = {node.name: M[i] for i, node in enumerate(actor.nodes)}
        if bank == "RobinHood" and line is not None:
            center, axis = line
            if (
                axis
                @ Rotation.from_quat(tracks["Staff", "rotation"][k]).as_matrix()[:, 1]
                < 0
            ):
                axis = -axis
            _pose(tracks, "Staff", k, center / px, axis)
        if (bank.startswith("Soldier A") or bank == "MerryManA") and k == 0:
            legs(
                actor,
                tracks,
                k,
                M,
                [([-21, 6, 0], [-1, 0, -1]), ([-21, 7, 11], [-1, 0, -1])],
            )
        gear(bank, k, world, tracks, px)
    if bank.startswith("Archer"):
        # The carrier obscures the resting wrist. Start the elbow bend a
        # little earlier so the forearm does not flip during the pickup.
        for bone, fraction in (
            ("LeftForeArm", 0.35),
            ("LeftArm", 0.2),
            ("RightArm", 0.2),
        ):
            arm = tracks[bone, "rotation"]
            start, middle = Rotation.from_quat(arm[:2])
            turn = (start.inv() * middle).as_rotvec()
            arm[0] = (start * Rotation.from_rotvec(fraction * turn)).as_quat()
    return tracks


def gear(bank, k, world, tracks, px):
    def put(name, pos, rot):
        if (name, "scale") not in tracks:
            tracks[name, "translation"] = np.zeros((4, 3), dtype="f")
            tracks[name, "rotation"] = np.tile(
                np.array([0, 0, 0, 1], dtype="f"), (4, 1)
            )
            tracks[name, "scale"] = np.ones((4, 3), dtype="f")
        _put(tracks, k, name, pos, rot)

    def palm(side):
        wrist = world[side + "Hand"][:3, 3]
        return wrist + 0.05 * _unit(wrist - world[side + "ForeArm"][:3, 3])

    if bank.startswith("Archer") and k == 0:
        _reach("Left", np.array([-27, 40, -14]) / px, world, tracks, k)
        _reach("Right", np.array([-27, 24, 11]) / px, world, tracks, k)
    if bank.startswith("Archer") or bank == "MerryManA":
        # The bow stays slung across the upper back during the lift.
        center, axis, normal = np.array(_BOW[k], float).reshape(3, 3)
        q = basis(axis, normal)
        p = center / px
        put("Bow", p, q)
        h = height(bank) / px
        for sign, name in ((1, "Upper string"), (-1, "Lower string")):
            tip = p + h * (sign * 0.356 * q[:, 1] - 0.129 * q[:, 2])
            put(name, tip, basis(-sign * q[:, 1], q[:, 2]))
            tracks[name, "scale"][k, 1] = 0.356
        pos, axis = np.array(_QUIVER[k], float).reshape(2, 3)
        put("Quiver", pos / px, basis(axis, [0, 0, 1]))
    if bank.startswith("Soldier A") or bank == "MerryManA":
        center, angles = np.array(
            (_ROUND if bank == "MerryManA" else _SHIELD)[k], float
        ).reshape(2, 3)
        q = Rotation.from_euler("YXZ", angles, degrees=True)
        reach = q.apply([0, 0.076, -0.073])
        grip = _reach("Left", center / px + reach, world, tracks, k)
        put("Shield", grip - reach, q.as_matrix())
    if bank.startswith("Soldier A") or bank in ("MerryManA", "Sherif", "sherif"):
        belt = (
            world["Hips"][:3, 3]
            + np.array([(5, -2, 4), (-1, -5, -5), (-4, -2, -5)][k]) / px
        )
        axis = _unit(np.array([(10, -19, 1), (-22, -7, -3), (-22, 0, -1)][k], float))
        put("Scabbard", belt, basis(-axis, [0, 0, 1]))
        put("Sword", belt - 0.059 * height(bank) * axis / px, basis(axis, [0, 0, 1]))
    if bank == "Scatlock":
        handle, head = np.array(_AXE[k], float).reshape(2, 3)
        axis = _unit(head - handle)
        grip = _reach("Right", (head - 9 * axis) / px, world, tracks, k)
        put("Axe", grip - 11 * axis / px, basis(axis, [1, 0, 0]))
    if bank == "WillScarlet":
        # The loose chain hangs below the eye even as the arm swings over.
        grip = palm("Right")
        ball = np.array([[-12, 21, 12], [12, 39, -14], [12, 31, -1]][k]) / px
        axis = _unit(ball + [0, 0.26, 0] - grip)
        _pose(tracks, "Flail", k, grip, axis)
        eye = grip + axis * 0.226 * 1.79
        _pose(tracks, "Chain", k, eye, _unit(ball - eye))


# Measured in native pixels in the carrier's coordinate frame.
_BOW = [
    (-23, 35, 0, 6, -6, 39, 0, -1, 0),
    (0, 46, 3, -38, 8, 21, 0, 1, 0),
    (6, 56, 4, -22, 28, 25, 1, 1, 0),
]
_QUIVER = [
    (-21, 36, 0, -8, 15, -18),
    (0, 45, 5, 16, -2, 18),
    (7, 55, 5, 11, -14, 18),
]
_SHIELD = [
    (-15, 24, -14, 145, -19, 39),
    (12, 30, -5, 134, -31, 39),
    (16, 32, 5, 103, -17, 35),
]
_ROUND = [
    (-18, 28, -13, 135, -18, 0),
    (6, 34, -5, 130, -27, 0),
    (10, 38, -3, 115, -19, 0),
]
_AXE = [
    (-37, 22, 30, -7, 39, 13),
    (20, 29, 44, 16, 23, 7),
    (15, 17, 38, 10, 32, 8),
]
