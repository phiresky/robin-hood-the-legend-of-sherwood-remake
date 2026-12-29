"""Refine Will's low-guard flail angle from the chain ball in sixteen facings."""

import numpy as np
from scipy.spatial.transform import Rotation

from guard_restore_ik import turn, unit
from repair_cast import validate
from repair_staff import images, silver

GAITS = {
    prefix + suffix
    for prefix in (
        "Waiting",
        "Walking",
        "WalkingBackwards",
        "StrafingRight",
        "StrafingLeft",
    )
    for suffix in ("Sword", "Shield")
}
LINKS = ("Chain", "FlailLink2", "FlailLink3", "FlailLink4", "FlailHead")


def retrace(clip, tr, px):
    """Rotate the handle, translating the whole hanging chain without stretching."""
    name = clip["name"]
    if name not in GAITS:
        return
    q = Rotation.from_quat(tr["Flail", "rotation"][:-1])
    direction = q.as_matrix()[:, :, 1]
    eye = tr["Chain", "translation"][:-1] * px
    anchor = tr["Flail", "translation"][:-1] * px
    head = Rotation.from_quat(tr["FlailHead", "rotation"][:-1]).as_matrix()[:, :, 1]
    ball = tr["FlailHead", "translation"][:-1] * px + head * 1.904
    desired = direction.copy()
    n = len(direction)
    for k in range(n):
        point = silver(list(images("WillScarlet", name, k)))
        if point is None or np.linalg.norm(point - ball[k]) > 6:
            continue
        desired[k] = unit(eye[k] + point - ball[k] - anchor[k])
    delta = (desired - direction) * np.linalg.norm(eye - anchor, axis=1, keepdims=True)
    loop = clip["extras"]["loop"]

    def write(node, key, values):
        tr[node, key] = validate(np.vstack([values, values[-1]]), key, n, loop)

    write(
        "Flail",
        "rotation",
        (Rotation.from_rotvec(turn(direction, desired)) * q).as_quat(),
    )
    for node in LINKS:
        write(node, "translation", tr[node, "translation"][:-1] + delta / px)
