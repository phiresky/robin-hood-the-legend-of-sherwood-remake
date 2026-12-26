"""Distribute rapid axial arm twists without moving the wrist or the grip."""

import numpy as np
from scipy.spatial.transform import Rotation


def relax(parent, child, offset):
    """Adjust interior keys around the bone axis and counterrotate its child."""
    axis = np.array(offset, dtype=float)
    axis /= np.linalg.norm(axis)
    angles = np.arange(-90, 91, 5)
    turns = Rotation.from_rotvec(np.deg2rad(angles[:, None]) * axis)
    for k in range(1, len(parent) - 1):
        a = Rotation.from_quat(parent[k]) * turns
        b = turns.inv() * Rotation.from_quat(child[k])
        changes = []
        for rotations, track in ((a, parent), (b, child)):
            for neighbor in (k - 1, k + 1):
                relative = rotations.inv() * Rotation.from_quat(track[neighbor])
                changes.append(np.rad2deg(relative.magnitude()))
        jumps = np.array(changes)
        current = len(angles) // 2
        if jumps[:, current].max() < 130:
            continue
        cost = jumps.max(axis=0) ** 2 + 0.12 * (jumps**2).sum(axis=0) + 0.25 * angles**2
        best = cost.argmin()
        if jumps[:, best].max() + 3 < jumps[:, current].max():
            parent[k] = a[best].as_quat()
            child[k] = b[best].as_quat()


def smooth(bank, clip, actor, tracks):
    if not (
        (bank == "RobinHood" and clip.name in ("Hitting", "HittingTarget"))
        or (bank == "MerryManBow" and "ClimbingLadder" in clip.name)
        or (bank.startswith("Soldier B") and clip.name == "StandingUp")
    ):
        return
    n = len(clip.extras["frames"])
    for side in ("Left", "Right"):
        for parent, child in (("Arm", "ForeArm"), ("ForeArm", "Hand")):
            relax(
                tracks[side + parent, "rotation"][:n],
                tracks[side + child, "rotation"][:n],
                actor.nodes[actor.names[side + child]].translation,
            )
