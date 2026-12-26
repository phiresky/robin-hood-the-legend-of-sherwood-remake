"""Keep Soldier A's shield on the left forearm at the top of a ladder."""

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import arm_pose
from batches import height
from refine_soldiers import world
from revisit_ladder import DOWN, LADDER

# Shield center (pixels), yaw, pitch, and roll, from the front and
# side views of the descent. The ascent reverses the first eight poses.
SHIELD = [
    (5, 31, 6, 43, -5, 24),
    (8, 28, 12, 53, -5, 26),
    (9, 24, 16, 50, -7, 26),
    (4, 17, 18, 24, 0, 9),
    (13, 11, 11, 109, 0, 46),
    (14, 11, 5, 92, -8, 58),
    (12, 9, 2, 93, -10, 57),
    (10, 8, 2, 110, 0, 38),
    (10, 44, 6, 93, -15, -66),
]


def repair(bank, action, actor, tracks):
    if not bank.startswith("Soldier A") or action not in LADDER:
        return
    count = len(tracks["Hips", "translation"]) - 1
    down = LADDER[action] == DOWN
    if count != (9 if down else 8):
        return
    h = np.ptp(actor.v[:, 1])
    scale = height(bank) / h
    bind = actor.transforms()
    for k in range(count):
        step = k if down else count - 1 - k
        x, y, z, yaw, pitch, roll = SHIELD[step]
        center = np.array([x, y, z]) / scale
        q = Rotation.from_euler("YXZ", [yaw, pitch, roll], degrees=True)
        M = world(actor, tracks, k)
        grip = center + q.apply([0, 0.076, -0.073])
        pole = [1, -1, -0.2] if step < 4 else [0.3, -1, -1]
        for (j, key), rot in arm_pose(
            actor, M, bind, h, "Left", grip, np.array(pole)
        ).items():
            name = actor.nodes[j].name
            if (name, key) in tracks:
                tracks[name, key][k] = Rotation.from_matrix(rot).as_quat()
        M = world(actor, tracks, k)
        wrist = M[actor.names["LeftHand"], :3, 3]
        tracks["Shield", "rotation"][k] = q.as_quat()
        tracks["Shield", "translation"][k] = wrist - q.apply([0, 0.045, 0])
