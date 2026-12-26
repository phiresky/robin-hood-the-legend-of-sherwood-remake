"""Reconstruct the archer's close-range parry, swings and bow thrusts."""

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import align
from refine_guards import hull, refine
from refine_ranged import _grasp
from refine_soldiers import distances, fit, world
from refine_staff import apply_pose
from repair_cast import tracks_for
from repair_guards import body_fit
from repair_mounted import _dimensions
from repair_ranged import _arm, _bow, _fits
from repair_soldiers import catalog
from revisit_nobles import _body

_PARRY = "ParryingLowRightSmalltalk"
_THRUST = "StrikingStraightStrongSword"
_LEFT = "StrikingLeftSword"
_EXECUTE = "ExecutingSword"
_DOWN = "StrikingDownSword"

# Height, advance, forward bend, shoulder yaw and right/left ankle depths
# from the front and side views. Each sequence starts in WaitingSword.
_POSES = {
    _PARRY: (
        (26, 1, 0.48, 0.12, 7, -6),
        (24, 1, 0.59, 0.19, 7, -6),
        (22, 1, 0.79, 0.34, 7, -6),
        None,
        (26, 1, 0.41, 0.26, 7, -6),
    ),
    _THRUST: (
        (27, -1, 0.19, 0.01, 7, -6),
        (25, -4, 0.14, -0.69, 7, -6),
        (25, 1, 0.57, -0.41, 7, 2),
        (23, 3, 0.78, -0.32, -8, 13),
        None,
        (26, 1, 0.52, -0.12, -6, -2),
    ),
    _LEFT: (
        (27, -1, 0.2, 0.35, 7, -6),
        (27, -2, 0.15, 0.93, 7, -6),
        (26, -3, 0.03, 1.52, 7, -6),
        None,
        (25, -1, 0.46, 1.1, 7, -6),
        (26, 2, 0.75, 0.86, 7, -6),
        (26, 1, 0.46, 0.39, 7, -6),
    ),
    _EXECUTE: (
        (26, 1, 0.45, -0.08, 7, -6),
        (26, 0, 0.49, -0.77, 7, -6),
        (26, 0, 0.45, -1.23, 7, -6),
        (25, 0, 0.13, -1.68, 7, -6),
        (24, 1, 0.6, -0.64, 7, -6),
        (23, 5, 0.88, 0.25, 7, -6),
        None,
        (26, 3, 0.57, 0.45, 7, -6),
    ),
    _DOWN: (
        (27, 0, 0.43, -0.65, 7, -6),
        (25, 4, 0.72, 0.44, 7, -6),
        (23, 7, 0.8, 1.02, 8, -5),
        None,
        (26, 3, 0.55, 0.49, 7, -6),
    ),
}


def select(bank, actions):
    return (
        actions & _POSES.keys() if bank.startswith("Archer") else set(),
        repair,
        ("WaitingSword",),
    )


def repair(bank, clip, actor, tracks, original):
    bind, h, px = _dimensions(actor, bank)
    start = tracks_for(
        actor, next(c for c in actor.a.animations if c.name == "WaitingSword")
    )
    for key in start.keys() & tracks.keys():
        tracks[key][0] = start[key][0]
    spine = actor.names["Spine02"]
    torso = world(actor, tracks, 0)[spine]
    reach = {}
    for side in ("Right", "Left"):
        pts = [bind[actor.names[side + j], :3, 3] for j in ("Arm", "ForeArm", "Hand")]
        reach[side] = np.linalg.norm(np.diff(pts, axis=0), axis=1).sum() + 0.031 * h
    action = clip.name
    if len(_POSES[action]) + 1 != len(clip.extras["frames"]):
        raise ValueError(f"{bank}/{action}: unexpected length")
    key = catalog()[bank]["actions"][action]["id"]
    for i, pose in enumerate(_POSES[action], 1):
        if pose is None:
            for t in tracks.values():
                t[i] = t[i - 1]
            continue
        y, z, pitch, yaw, right, left = pose
        _body(
            actor, tracks, i, bind, px, (y, pitch, yaw, (5, right - z), (5, left - z))
        )
        tracks["Hips", "translation"][i, 2] += z * 100 / px
        m = world(actor, tracks, i)
        row = _fits()["Archer03"][action][i]
        center = np.array(row[:3]) / 32
        axes = Rotation.from_rotvec(row[3:6]).as_matrix()
        # The fitted bow is symmetric. Resolve its end swaps using the
        # hand order seen in the side views, including the follow-through.
        flip = (action == _LEFT and i in (1, 5, 6, 7)) or (
            action == _EXECUTE and i in (4, 8)
        )
        if (axes[0, 1] < 0) != flip:
            axes[:, :2] *= -1
        if action == _LEFT and i in (5, 6):
            # Spread the axial roll over both sides of the fast sweep.
            roll = -21 if i == 5 else 18
            axes = axes @ Rotation.from_euler("y", roll, degrees=True).as_matrix()
        left, right = 0.17, -0.17
        if action == _DOWN and i == 3:
            left, right = 0.45, 0.12
        if action == _LEFT and i == 6:
            left, right = 0.45, 0.12
        offsets = {
            side: along * axes[:, 1]
            - 0.129 * h * (along / (0.356 * h)) ** 2 * axes[:, 2]
            for side, along in (("Left", left), ("Right", right))
        }
        goals = {side: center + off for side, off in offsets.items()}
        if action != _LEFT:
            m = body_fit(actor, tracks, i, m, goals, reach, px)
        for side, goal in goals.items():
            _arm(actor, tracks, m, bind, h, i, side, goal)
        fields = distances(bank, key, i)
        apply_pose(
            actor,
            tracks,
            i,
            fit(actor, tracks, i, fields, px, np.zeros((2, 3)), True),
            px,
        )
        m = world(actor, tracks, i)
        if action != _LEFT:
            m = body_fit(actor, tracks, i, m, goals, reach, px)
        for _ in range(8):
            for side, off in offsets.items():
                center = _grasp(actor, m, side, center + off) - off
        for side, off in offsets.items():
            _arm(actor, tracks, m, bind, h, i, side, center + off)
        _bow(tracks, i, h, center, axes, None)
        target = hull("Archer00", action, i)
        if target is not None:
            refine(actor, tracks, i, px, target, False, False, preserve_hands=True)
        shift = world(actor, tracks, i)[spine] @ np.linalg.inv(torso)
        p = tracks["Quiver", "translation"]
        q = tracks["Quiver", "rotation"]
        p[i] = shift[:3, :3] @ p[0] + shift[:3, 3]
        q[i] = (
            Rotation.from_matrix(shift[:3, :3]) * Rotation.from_quat(q[0])
        ).as_quat()

    if action == _LEFT:
        _steady(actor, tracks, "Right", _POSES[action])
    elif action in (_THRUST, _DOWN):
        _steady(actor, tracks, "Left", _POSES[action])

    # The undrawn string rotates rigidly with the bow.
    n = len(_POSES[action]) + 1
    bow = Rotation.from_quat(tracks["Bow", "rotation"][:n])
    for name in ("Upper string", "Lower string"):
        q = tracks[name, "rotation"]
        q[:n] = (bow * (bow[0].inv() * Rotation.from_quat(q[0]))).as_quat()


def _steady(actor, tracks, side, poses):
    weight = np.cumsum([False] + [p is not None for p in poses])
    weight = weight / weight[-1]
    n = len(weight)
    # The upper and lower arms cross their bind axes during the backswing.
    # Transport each twist along the swing, distributing the final correction
    # over the moving frames. Keep both elbow and palm positions unchanged.
    for bone, child in (
        (side + "Arm", side + "ForeArm"),
        (side + "ForeArm", side + "Hand"),
    ):
        track = tracks[bone, "rotation"]
        local = np.array(actor.nodes[actor.names[child]].translation, dtype=float)
        local /= np.linalg.norm(local)
        old = Rotation.from_quat(track[:n]).as_matrix()
        frames = [old[0]]
        for current in old[1:]:
            prev = frames[-1]
            frames.append(align(prev @ local, current @ local) @ prev)
        residual = Rotation.from_matrix(frames[-1].T @ old[-1]).as_rotvec()
        turn = Rotation.from_rotvec(weight[:, None] * residual)
        new = Rotation.from_matrix(frames) * turn
        track[:n] = new.as_quat()
        if child == side + "ForeArm":
            forearm = tracks[child, "rotation"]
            forearm[:n] = (
                new.inv() * Rotation.from_matrix(old) * Rotation.from_quat(forearm[:n])
            ).as_quat()
