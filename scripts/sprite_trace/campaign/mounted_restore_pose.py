"""Measured landmarks and rigid pose changes for the three mounted characters.

The 16 synchronized views of each pose share a ground anchor. The landmarks
use native pixel units above that anchor. All three liveries share the same
silhouettes to within isolated one-pixel differences. The short and reversed
actions index the same records as their longer counterparts.
"""

import json
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

import numpy as np
from scipy.spatial.transform import Rotation

from guard_restore_ik import apply, exp, norm, transpose, turn, unit


@lru_cache(maxsize=1)
def table():
    """Each action indexes a shared table of observed poses.

    After the hand assignment, each row contains five XYZ triples for the
    ball, swivel, grip, helmet and browband, followed by the muzzle XYZ.
    The final four groups give the lateral position, lift, forward position
    and knee or hock depth of the left and right forefeet, then hindfeet.
    Those four groups use the horse's heading. The raised forefeet during
    a rear use a separate high-kick curve.
    """
    return json.loads(
        Path(__file__).with_name("mounted_restore_targets.json").read_text()
    )


class Targets(NamedTuple):
    sides: np.ndarray
    flail: np.ndarray
    helmet: np.ndarray
    bridle: np.ndarray
    hooves: np.ndarray


def evidence(rows):
    track = table()
    refs = [track["targets"][track["actions"][name][k]] for name, k in rows]
    sides = np.array([item[0] for item in refs])
    goals = np.array([item[1:10] for item in refs]).reshape(-1, 3, 3)
    # The alerted stop passes through the same cross-body silhouette as
    # the upright stop, but immediately returns to the right-hand guard.
    for i, slot in enumerate(rows):
        if slot == ("TransitionRunningAlertedWaitingAlerted", 5):
            sides[i] = "Right"
            goals[i, 1:] = [[11.0, 63.0, 12.0], [-5.0, 59.0, 8.0]]
    return Targets(
        sides,
        goals,
        np.array([item[10:13] for item in refs]),
        np.array([item[13:19] for item in refs]).reshape(-1, 2, 3),
        np.array([item[19:] for item in refs]).reshape(-1, 4, 4),
    )


def descendants(a, node):
    return [node] + [
        child
        for index in (a.nodes[node].children or [])
        for child in descendants(a, index)
    ]


def rotate(a, world, node, delta):
    group = descendants(a, a.names[node])
    branch = world[:, group].copy()
    center = branch[:, :1, :3, 3].copy()
    branch[:, :, :3, 3] = center + apply(delta[:, None], branch[:, :, :3, 3] - center)
    branch[:, :, :3, :3] = delta[:, None] @ branch[:, :, :3, :3]
    world[:, group] = branch


def local_changes(a, world, nodes):
    parent = {child: i for i, n in enumerate(a.nodes) for child in (n.children or [])}
    changes = {}
    for name in nodes:
        n = a.names[name]
        matrix = world[:, n, :3, :3]
        if n in parent:
            matrix = transpose(world[:, parent[n], :3, :3]) @ matrix
        changes[name, "rotation"] = Rotation.from_matrix(matrix).as_quat()
    return changes


def lean(a, w, rows, px, helmet, ball, sides):
    # Split the bend between lumbar and thoracic joints. Limit movement at
    # either articulation, especially where the helmet is partly obscured.
    center = w[:, a.names["Spine02"], :3, 3]
    current = w[:, a.names["Head"], :3] @ [0.0, 0.084, -0.014, 1.0]
    desired = turn(unit(current - center), unit(helmet / px - center))
    angle = norm(desired)
    amount = np.clip((angle - 0.025) * 0.96, 0.0, 0.95)
    motion = unit(desired) * amount
    weight = np.array(
        [
            (
                float(k <= (8 if act == "DyingUpright" else 7))
                if act.startswith("Dying")
                else float("Dead" not in act)
            )
            for act, k in rows
        ]
    )
    motion *= weight[:, None]
    # Avoid injecting one-pixel helmet quantization into a steady hold.
    linked = np.array([bool(k) for _, k in rows[1:]], dtype=float)
    delta = np.diff(motion, axis=0)
    adjust = delta * linked[:, None] * 0.21 / (1.0 + (norm(delta) / 0.26) ** 2)
    motion[:-1] += adjust
    motion[1:] -= adjust
    world = w.copy()
    for name, f in [("Spine02", 0.72), ("Spine01", 0.32), ("neck", -0.23)]:
        rotate(a, world, name, exp(motion * f))
    # Reach from the chest on fully extended blows. Avoid stretching the
    # arm when the observed head of the flail lies outside the reach sphere.
    start = world[:, a.names["Spine02"], :3, 3]
    arm = world[:, a.names["RightArm"], :3, 3]
    ray = ball - arm * px
    axis = unit(np.cross(arm - start, ray))
    reach = np.clip((norm(ray) - 44.0) * 0.043, 0.0, 0.212)
    reach[sides != "Right"] = 0.0
    extra = axis * reach
    for name, f in [("Spine02", 0.57), ("Spine01", 0.43), ("neck", -0.58)]:
        rotate(a, world, name, exp(extra * f))
    return world, local_changes(a, world, ("Spine02", "Spine01", "neck"))


def segment_frame(direction, axis):
    """Align the longitudinal and hinge axes even for an upside-down limb."""
    y = -unit(direction)
    z = unit(np.cross(axis, y))
    x = np.cross(y, z)
    return np.stack((x, y, z), axis=-1)
