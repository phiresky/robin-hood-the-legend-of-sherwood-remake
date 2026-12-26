"""Constrain support intervals in walk, crouch and run cycles."""

import numpy as np

from armfit import unit
from refine_soldiers import world
from repair_mounted import _dimensions
from revisit_ranged import legs


def support(points, advance):
    """Fit planted toes in world space, leaving the forward swing free."""
    n = len(points)
    following = np.roll(points, -1, axis=0)
    stride = np.roll(np.asarray(advance, dtype=float), -1)
    low = np.min(points[:, 1]) + 1.65
    forward = following[:, 2] - points[:, 2]
    planted = (np.maximum(points[:, 1], following[:, 1]) < low) & (forward < 0)
    # A linked stance can cross the wrap key. Keep the mean placement
    # and remove drift only along connected pairs of supporting frames.
    D = (np.roll(np.eye(n), -1, axis=0) - np.eye(n))[planted]
    gap = D @ points[:, [0, 2]]
    gap[:, 1] += stride[planted]
    delta = np.zeros_like(points)
    delta[:, [0, 2]] = np.linalg.solve(np.eye(n) * 0.12 + D.T @ D, -D.T @ gap)
    # At toe-off, add clearance only while the foot passes the planted leg.
    passing = np.minimum(forward, np.roll(forward, 1)) > 2
    delta[passing, 1] = np.clip(low + 0.75 - points[passing, 1], 0, 1.8)
    return delta * np.minimum(
        1, 2.4 / np.maximum(np.linalg.norm(delta, axis=1, keepdims=True), 0.001)
    )


def select(bank, actions):
    keys = {"WalkingCrouched", "RunningUpright", "WalkingUpright"}
    if bank.startswith("Knight") or bank == "Scatlock":
        keys.clear()
    return keys & actions, repair, ()


def repair(bank, clip, actor, tracks, original):
    frames = clip.extras["frames"]
    if not clip.extras["loop"] or len(frames) < 4:
        return
    _, _, px = _dimensions(actor, bank)
    poses = np.stack([world(actor, tracks, k) for k in range(len(frames))])
    corrections = []
    for side in ("Left", "Right"):
        i = actor.names.get(side + "ToeBase")
        if i is None:
            return
        corrections.append(support(poses[:, i, :3, 3] * px, [row[1] for row in frames]))
    for k, m in enumerate(poses):
        if max(np.linalg.norm(d[k]) for d in corrections) < 0.2:
            continue
        targets = []
        for side, delta in zip(("Left", "Right"), corrections, strict=True):
            hip, knee, ankle = [
                m[actor.names[side + j], :3, 3] for j in ("UpLeg", "Leg", "Foot")
            ]
            axis = unit(ankle - hip)
            pole = knee - hip - axis * ((knee - hip) @ axis)
            if np.linalg.norm(pole) < 1e-4:
                pole = np.array([0.0, 0.0, 1.0])
            targets.append(((ankle + delta[k] / px) * 32, pole))
        legs(actor, tracks, k, m, targets)
