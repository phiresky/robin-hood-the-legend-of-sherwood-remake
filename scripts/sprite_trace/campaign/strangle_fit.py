"""Reconstruct the twelve-pose backward stagger shared by the two victim clips."""

from functools import lru_cache

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import arm_pose
from batches import height
from refine_soldiers import distances, fit, world
from refine_staff import apply_pose

# Displacement and hand targets in sprite pixels. The right fist extends
# outwards during the stagger and returns to the collar before recovery.
BACK = [0, -1, -6, -8, -11, -10, -9, -8, -6, -2, 1, 0]
RIGHT = np.array(
    [
        [-7, 31, 3],
        [-7, 32, 1],
        [-6, 43, -5],
        [-14, 44, -10],
        [-19, 44, -13],
        [-13, 47, -15],
        [-6, 46, -15],
        [-7, 46, -13],
        [-6, 43, -5],
        [-6, 30, 0],
        [-8, 34, 4],
        [-8, 32, 4],
    ]
)
LEFT = np.array(
    [
        [4, 31, 4],
        [5, 30, 1],
        [7, 32, -2],
        [7, 35, -5],
        [9, 38, -8],
        [9, 37, -7],
        [9, 35, -5],
        [7, 33, -4],
        [7, 32, -2],
        [9, 27, 1],
        [9, 32, 5],
        [6, 32, 4],
    ]
)

# Both actions reuse the same frames. Retain the twelve fields until
# both have been solved for this bank, with a bounded working set.
_fields = lru_cache(maxsize=12)(distances)


def repair(bank, action, actor, tracks):
    if (
        action not in ("BeingStrangled", "Placeholder155")
        or len(tracks["Hips", "translation"]) != 13
    ):
        return
    h = np.ptp(actor.v[:, 1])
    scale = height(bank) / h
    bind = actor.transforms()
    for k, z in enumerate(BACK):
        # Leave the settled endpoints untouched. Their arm posture
        # and equipment placement vary across the classes.
        if k in (0, 11) or (k == 1 and ("Pole", "scale") in tracks):
            continue
        old = world(actor, tracks, k)
        shift = np.array([0, 0.35 * min(0, z), z]) / scale
        tracks["Hips", "translation"][k] += np.linalg.solve(
            old[actor.names["Armature"], :3, :3], shift
        )
        M = world(actor, tracks, k)
        for side, goal, pole in [
            ("Right", RIGHT[k], [-1, -0.55, 0.15]),
            ("Left", LEFT[k], [1, -0.35, -0.2]),
        ]:
            for (j, key), rot in arm_pose(
                actor, M, bind, h, side, goal / scale, np.array(pole)
            ).items():
                name = actor.nodes[j].name
                if (name, key) in tracks:
                    tracks[name, key][k] = Rotation.from_matrix(rot).as_quat()
        fields = _fields(bank, 164, k)
        if len(fields) == 16:
            correction = fit(actor, tracks, k, fields, scale, np.zeros((2, 3)), True)
            apply_pose(actor, tracks, k, correction, scale)
        new = world(actor, tracks, k)
        for name, path in tracks:
            if path != "scale" or not tracks[name, path][k].any():
                continue
            if name == "Shield":
                wrist = new[actor.names["LeftHand"], :3, 3]
                elbow = new[actor.names["LeftForeArm"], :3, 3]
                tracks[name, "translation"][k] = (
                    0.67 * wrist + 0.33 * elbow + h * np.array([0.036, -0.02, 0.024])
                )
                tracks[name, "rotation"][k] = Rotation.from_euler(
                    "yxz", [60, -13, -12], degrees=True
                ).as_quat()
                continue
            if name == "Pole":
                j = actor.names["LeftHand"]
                tracks[name, "translation"][k] += new[j, :3, 3] - old[j, :3, 3]
                continue
            base = (
                "Spine02"
                if name in ("Bow", "Quiver", "Upper string", "Lower string")
                else "Hips"
            )
            j = actor.names[base]
            T = new[j] @ np.linalg.inv(old[j])
            tracks[name, "translation"][k] = (
                T[:3, :3] @ tracks[name, "translation"][k] + T[:3, 3]
            )
            tracks[name, "rotation"][k] = (
                Rotation.from_matrix(T[:3, :3])
                * Rotation.from_quat(tracks[name, "rotation"][k])
            ).as_quat()
