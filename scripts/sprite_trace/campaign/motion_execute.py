"""Fit the two-handed halberd and crossbow lunges over a planted rear foot."""

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import align
from refine_guards import hull, refine
from refine_ranged import _CLIPS, _POSES, _grasp
from refine_soldiers import distances, fit, world
from refine_staff import apply_pose
from repair_guards import body_fit, observations
from repair_mounted import _dimensions
from repair_ranged import _arm, _put, basis
from repair_soldiers import catalog
from revisit_nobles import _body

# Pelvis (height, advance), pitch, shoulder yaw and front ankle advance
# from the front and side views. The rear boot stays back during the lunge.
_HALBERD = (
    (26, 1, 0.57, -0.77, 4),
    (24, 1, 0.61, -1, 4),
    (25, 1, 0.34, -1.16, 4),
    (25, 4, 0.54, -0.99, 8),
    (24, 13, 0.65, -0.88, 17),
    (24, 13, 0.65, -0.88, 17),
    (24, 8, 0.60, -0.81, 10),
)
_STOCK = (
    (25, 1, 0.57, -0.58, 2),
    (25, 2, 0.56, -0.92, 5),
    (25, 3, 0.43, -1.25, 9),
    (25, 4, 0.36, -1.61, 10),
    (24, 4, 0.48, -1.82, 10),
    (23, 5, 0.67, -1.24, 10),
    (24, 10, 0.63, -0.17, 10),
    (24, 10, 0.63, -0.17, 10),
    (24, 6, 0.60, -0.16, 6),
)


def select(bank, actions):
    enabled = bank.startswith(("Guard A", "Crossbowman"))
    return actions & {"ExecutingSword"} if enabled else set(), repair, ()


def repair(bank, clip, actor, tracks, original):
    guard = bank.startswith("Guard A")
    bind, h, px = _dimensions(actor, bank)
    reach = {}
    for side in ("Right", "Left"):
        pts = [bind[actor.names[side + j], :3, 3] for j in ("Arm", "ForeArm", "Hand")]
        reach[side] = np.linalg.norm(np.diff(pts, axis=0), axis=1).sum() + 0.031 * h
    key = catalog()[bank]["actions"][clip.name]["id"]
    poses = _HALBERD if guard else _STOCK
    if len(poses) != len(clip.extras["frames"]):
        raise ValueError(f"{bank}/{clip.name}: unexpected length")
    for k, (y, z, pitch, yaw, left) in enumerate(poses):
        pose = (y, pitch, yaw, (5, -z), (5, left - z))
        _body(actor, tracks, k, bind, px, pose)
        tracks["Hips", "translation"][k, 2] += z * 100 / px
        m = world(actor, tracks, k)
        if guard:
            center, axis, _, _ = observations("Guard A00", clip.name)[k]
            if axis[2] < 0:
                axis = -axis
            rotation = Rotation.from_matrix(
                align([0, 1, 0], axis)
            ) * Rotation.from_euler("y", (90, 90, 75, 30, 15, 15, 75)[k], degrees=True)
            axes = rotation.as_matrix()
            prop = "Pole"
            origin_offset = -5 * axis / px
            center = center / px
            rear = (-14, -12, -15, -19, -25, -25, -21)[k]
            offsets = [
                (side, along / px * axis)
                for side, along in (("Right", rear), ("Left", rear + 16))
            ]
        else:
            mark = np.array(_POSES[_CLIPS[clip.name][k]])
            center = mark[:3] / (10 * px)
            axes = basis(mark[3:6], mark[6:9])
            prop = "Crossbow"
            origin_offset = np.zeros(3)
            offsets = [
                (side, axes @ [0, -0.031, along])
                for side, along in (("Right", -0.24), ("Left", -0.025))
            ]
        goals = {side: center + offset for side, offset in offsets}
        m = body_fit(actor, tracks, k, m, goals, reach, px)
        for side, offset in offsets:
            _arm(actor, tracks, m, bind, h, k, side, center + offset)
        fields = distances(bank, key, k)
        apply_pose(
            actor,
            tracks,
            k,
            fit(actor, tracks, k, fields, px, np.zeros((2, 3)), True),
            px,
        )
        m = world(actor, tracks, k)
        m = body_fit(actor, tracks, k, m, goals, reach, px)
        for _ in range(8):
            for side, offset in offsets:
                center = _grasp(actor, m, side, center + offset) - offset
        for side, offset in offsets:
            _arm(actor, tracks, m, bind, h, k, side, center + offset)
        _put(tracks, k, prop, center + origin_offset, axes)
        if guard:
            target = hull("Guard A00", clip.name, k)
            if target is not None:
                refine(actor, tracks, k, px, target, False, False)
    if not guard:
        _steady_support(actor, tracks, len(_STOCK))


def _steady_support(actor, tracks, n):
    # The upper and lower arms cross their bind axes during the backswing.
    # Transport each twist along the swing, distributing the final correction
    # over the moving frames. Keep both elbow and palm positions unchanged.
    for bone, child in (("LeftArm", "LeftForeArm"), ("LeftForeArm", "LeftHand")):
        track = tracks[bone, "rotation"]
        local = np.array(actor.nodes[actor.names[child]].translation, dtype=float)
        local /= np.linalg.norm(local)
        old = Rotation.from_quat(track[:n]).as_matrix()
        frames = [old[0]]
        for current in old[1:]:
            prev = frames[-1]
            frames.append(align(prev @ local, current @ local) @ prev)
        residual = Rotation.from_matrix(frames[-1].T @ old[-1]).as_rotvec()
        # Finish the correction before the repeated impact pose.
        weight = np.minimum(np.arange(n), 6) / 6
        turn = Rotation.from_rotvec(weight[:, None] * residual)
        new = Rotation.from_matrix(frames) * turn
        track[:n] = new.as_quat()
        if child == "LeftForeArm":
            forearm = tracks[child, "rotation"]
            forearm[:n] = (
                new.inv() * Rotation.from_matrix(old) * Rotation.from_quat(forearm[:n])
            ).as_quat()
