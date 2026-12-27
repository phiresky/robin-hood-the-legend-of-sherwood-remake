"""Re-anchor weapon paths that need a large change in direction or attachment.

Invoke from output/cast with source and destination GLB folders and bank names.
Each action uses one shared path in 3D for all facings and palette variants.
"""

import argparse
from pathlib import Path

import numpy as np
from batches import height
from refine_robin import _world
from repair_cast import refit
from repair_robin import _reach, _unit
from scipy.spatial.transform import Rotation

# Position of the hilt followed by the direction of the blade in map space.
# The greatsword stays across both hands throughout the roll.
_ROLL = (
    (-8, 8.6, 10.8, 35, 0.5, -0.5),
    (-3, 21.6, -5.6, 34, 0, -9),
    (-8, 10.1, -10.6, 35, -0.5, 0.5),
    (-8, 1.4, -3.2, 35, 0.5, 1),
)
# Face centers in native pixels with intrinsic YXZ rotations in degrees.
# The point of the shield follows the raised left arm toward the ladder.
_DOWN = (
    (10, 40, 7, 85, -34, -78),
    (10, 40, 7, 85, -34, -78),
    (10, 41, 7, 85, -34, -80),
    (10, 42, 7, 85, -34, -83),
    (10, 44, 8, 85, -34, -86),
    (10, 47, 8, 85, -34, -89),
    (10, 47, 8, 85, -34, -80),
    (10, 46, 8, 85, -34, -80),
    (10, 45, 8, 85, -34, -85),
    (10, 44, 8, 85, -34, -88),
    (10, 42, 7, 85, -34, -85),
    (10, 41, 7, 85, -34, -82),
)
_FALL = (
    (11, 33, 10, 75, -14, 15),
    (11, 30, 9, 75, -15, 21),
    (11, 24, 8, 79, -10, 8),
    (12, 23, 6, 82, -11, 11),
)
_FORK = (
    (-6, 17, 4, 0.28, 0.46, -0.84),
    (-3, 22, 11, 0.80, 0.27, -0.54),
    (-2, 18, 22, 0.65, 0.70, -0.29),
    (0, 24, 17, -0.17, 0.98, -0.08),
    (3, 18, 17, -0.24, 0.71, 0.66),
    # Key 5 is the existing return to a two-hand idle grip.
)
_ENTRY = "TransitionWaitingUprightClimbingLadderUp"
_EXIT = "TransitionClimbingLadderDownWaitingUpright"
_JUMP = "TransitionWaitingSwordJumpingLongSword"


def targets(bank):
    if bank.startswith("Soldier B"):
        return {"Rolling"}
    if bank.startswith("Soldier A"):
        return {
            action + suffix
            for action in ("ClimbingLadderDown", "ClimbingLadderUp", _ENTRY, _EXIT)
            for suffix in ("", "Alerted")
        } | {"DyingSword", "DyingUpright"}
    if bank == "RobinTown":
        return {_JUMP}
    if bank == "MerryManB":
        return {"StandingUpSword"}
    return set()


def _direction(axis):
    y = _unit(np.asarray(axis, float))
    z = _unit(np.cross([0, 1, 0], y))
    return Rotation.from_matrix(np.column_stack((np.cross(y, z), y, z))).as_quat()


def _held(tr, k, world, px, position, axis, weapon):
    direction = _unit(np.asarray(axis, float))
    center = np.asarray(position, float) / px
    if weapon == "Sword":
        left, right = 2.1, -2.1
    else:
        # The fork extends farther above its scene pivot than below it.
        center -= 6 * direction / px
        left, right = 15, 3
    for side, offset in (("Left", left), ("Right", right), ("Left", left)):
        shift = direction * offset / px
        center = _reach(side, center + shift, world, tr, k) - shift
    tr[weapon, "translation"][k] = center
    tr[weapon, "rotation"][k] = _direction(direction)


def _shield(actor, tr, k, world, px, row):
    q = Rotation.from_euler("YXZ", row[3:], degrees=True)
    center = np.array(row[:3], dtype=float) / px
    grip = q.apply([0, 0.045, -0.104])
    palm = _reach("Left", center + grip, world, tr, k)
    # Swivel about the fixed shoulder-to-palm line if the old elbow
    # pole directs the arm through the newly raised shield.
    pose = _world(actor, tr, k)
    root = pose["LeftArm"][:3, 3]
    arm = pose["LeftForeArm"][:3, 3] - root
    normal = q.apply([0, 0, 1])
    axis = _unit(palm - root)
    angles = np.radians(np.arange(-100, 101, 2))
    swivel = Rotation.from_rotvec(angles[:, None] * axis)
    depths = ((root + swivel.apply(arm)) - (palm - grip)) @ normal * px
    cost = angles**2 + np.maximum(0, depths + 3.0) ** 2
    best = cost.argmin()
    if angles[best]:
        corrected = swivel[best].as_matrix() @ pose["LeftArm"][:3, :3]
        local = np.linalg.solve(pose["LeftShoulder"][:3, :3], corrected)
        tr["LeftArm", "rotation"][k] = Rotation.from_matrix(local).as_quat()
    tr["Shield", "scale"][k] = 1
    tr["Shield", "translation"][k] = palm - grip - q.apply([0, 0, 0.063])
    tr["Shield", "rotation"][k] = q.as_quat()


def hook(bank, clip, actor, tr, original):
    name = clip.name
    if name not in targets(bank):
        return
    expected = {
        "Rolling": 4,
        "StandingUpSword": 6,
        _JUMP: 4,
        "DyingSword": 8,
        "DyingUpright": 8,
    }
    count = expected.get(name, 12 if name.startswith("ClimbingLadder") else 2)
    if len(clip.extras["frames"]) != count:
        raise ValueError(f"{bank}/{name} requires {count} poses")
    px = height(bank) / np.ptp(actor.v[:, 1])
    if name == "Rolling" or name == "StandingUpSword":
        path, weapon = (_ROLL, "Sword") if name == "Rolling" else (_FORK, "Pole")
        for k, row in enumerate(path):
            _held(tr, k, _world(actor, tr, k), px, row[:3], row[3:], weapon)
    elif name == _JUMP:
        tr["Sword", "rotation"][0] = _direction([0.49, 0.72, -0.5])
    elif name.startswith("Dying"):
        for k, row in enumerate(_FALL):
            _shield(actor, tr, k, _world(actor, tr, k), px, row)
        if name == "DyingSword":
            tr["Sword", "translation"][1] = _reach(
                "Right", np.array([-2, 31, 9]) / px, _world(actor, tr, 1), tr, 1
            )
            tr["Sword", "rotation"][1] = _direction([0.18, -0.34, -0.92])
            tr["Sword", "translation"][0] = _reach(
                "Right", np.array([-2, 33, 11]) / px, _world(actor, tr, 0), tr, 0
            )
            tr["Sword", "rotation"][0] = _direction([0.29, 0.50, -0.8])
    elif name.startswith("ClimbingLadder"):
        path = _DOWN if "Down" in name else _DOWN[::-1]
        for k, row in enumerate(path):
            _shield(actor, tr, k, _world(actor, tr, k), px, row)
    else:
        k = 1 if name.startswith(_ENTRY) else 0
        _shield(actor, tr, k, _world(actor, tr, k), px, (11, 33, 10, 74, -26, -46))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("banks", nargs="+")
    args = parser.parse_args()
    args.destination.mkdir(parents=True, exist_ok=True)
    for bank in args.banks:
        if not targets(bank):
            parser.error(f"Unsupported bank {bank}")
        file = bank + ".glb"
        refit(
            args.source / file,
            args.destination / file,
            only=targets(bank),
            hook=hook,
            isolated=True,
        )
