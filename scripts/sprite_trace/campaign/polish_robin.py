"""Refit Robin's staff combat to the original sixteen-direction sprites."""

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.spatial.transform import Rotation

from batches import height
from refine_soldiers import VIEWS, distances, fit, world
from refine_staff import apply_pose, palm
from repair_robin import _measurements, _pose, _reach, _unit
from repair_soldiers import catalog


def repair(bank, action, actor, tracks):
    if bank != "RobinHood" or ("Staff", "translation") not in tracks:
        return
    i = catalog()[bank]["actions"][action]["id"]
    # The combat action IDs say Sword even though Robin wields a staff.
    if not (54 <= i <= 79 or action == "Provoking"):
        return
    n = len(tracks["Staff", "translation"]) - 1
    lines = _measurements(bank, action, n)
    # The low sweep and crouch exceed one linearized step. Recompute
    # silhouette correspondences and elbow poles after fitting this pass.
    for _ in range(2 if action == "ExecutingSword" else 1):
        _refit(bank, action, i, actor, tracks, lines)


def _refit(bank, action, i, actor, tracks, lines):
    h = np.ptp(actor.v[:, 1])
    scale = height(bank) / h
    sides = ("Right", "Left")
    targets = []
    corrections = []
    for k, line in enumerate(lines):
        pose = world(actor, tracks, k)
        old = tracks["Staff", "translation"][k]
        axis = Rotation.from_quat(tracks["Staff", "rotation"][k]).as_matrix()[:, 1]
        center = old.copy()
        if line is not None:
            (a, b), support = line
            if support > 125 and 54 < np.linalg.norm(b - a) < 76:
                center = (a + b) * 0.5 / scale
                direction = _unit(b - a)
                axis = direction if direction @ axis > 0 else -direction
        hands = np.array([palm(actor, pose, s, h) for s in sides])
        # Permit a slide along the staff, keeping the hands apart. During
        # the execution sweep Robin drives its lower end nearly to the floor.
        along = (hands - center) @ axis
        sign = 1 if along[0] > along[1] else -1
        half = np.clip(abs(along[1] - along[0]) * 0.5, 0.16, 0.28)
        mid = np.clip(np.mean(along), -0.22, 0.22)
        grip = mid + sign * half * np.array([1, -1])
        targets.append((center, axis, grip))
        delta = (center + grip[:, None] * axis - hands) * scale
        fields = distances(bank, i, k)
        if len(fields) != len(VIEWS):
            raise ValueError(f"Missing directions in {action} at {k}")
        corrections.append(fit(actor, tracks, k, fields, scale, delta, True))
    for k, x in enumerate(gaussian_filter1d(corrections, 0.43, axis=0, mode="nearest")):
        apply_pose(actor, tracks, k, x, scale)
        pose = world(actor, tracks, k)
        matrices = {node.name: pose[index] for index, node in enumerate(actor.nodes)}
        center, axis, grip = targets[k]
        # Project the center into both arms' reachable region, then solve
        # once more at that common center to retain a two-handed grip.
        for _ in range(2):
            for side, offset in zip(sides, grip):
                goal = center + offset * axis
                center += _reach(side, goal, matrices, tracks, k) - goal
        for side, offset in zip(sides, grip):
            _reach(side, center + offset * axis, matrices, tracks, k)
        _pose(tracks, "Staff", k, center, axis)
