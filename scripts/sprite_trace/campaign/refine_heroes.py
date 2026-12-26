"""Refine armed poses against all sixteen source silhouettes in native pixels."""

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

from repair_civilians import JOINTS, NORMALS, PROJ, _prepare, _reference
from repair_heroes import _orient, _reach, _unit

_ACTIONS = (
    "Striking",
    "Executing",
    "Parrying",
    "BeingStunned",
    "BeingHit",
    "Crenel",
    "JumpingLongSword",
    "HittingTarget",
    "Shield",
    "ExtractingArrowSword",
    "CrouchedClimbingWall",
    "ClimbingWallUpWaitingCrouched",
    "StandingUpSword",
    "Rolling",
)
# Orthogonal side and front measurements of the shield's centre. It lifts
# progressively, then rotates across the body and briefly faces backwards.
_PARRY = (
    ((-2, 31, 20), (19, -33, 12)),
    ((-4, 38, 16), (40, -49, 19)),
    ((-4, 38, 16), (40, -49, 19)),
    ((13, 45, 7), (136, -57, -30)),
    ((15, 44, 0), (155, -48, -40)),
    ((10, 40, 9), (89, -67, -17)),
)


def _guard(action, actor, tracks, k, world, zoom):
    attack = action == "ParryingShield"
    if (action == "RaisingShield" and k < 3) or (action == "LoweringShield" and k > 1):
        return
    pos, angles = _PARRY[k if attack else 0]
    target = np.array(pos, dtype=float)
    if not attack:
        target += world[actor.names["Hips"], :3, 3] * zoom - [0, 24, 2]
    q = Rotation.from_euler("YXZ", angles, degrees=True)
    normal = q.as_matrix()[:, 2]
    grip = _reach(
        actor, tracks, k, "Right", target - 2 * normal, zoom, world, "WillScarlet"
    )
    tracks["Shield", "translation"][k] = (grip + normal * 2) / zoom
    tracks["Shield", "rotation"][k] = q.as_quat()
    # The free hand stays down and behind the raised shield.
    wrist = world[actor.names["Hips"], :3, 3] * zoom + [9, 4, 10]
    v = _reach(actor, tracks, k, "Left", wrist, zoom, world, "WillScarlet")
    axis = _unit(np.array([0.18, -0.34, -1]))
    tracks["Flail", "translation"][k] = v / zoom
    tracks["Chain", "translation"][k] = v / zoom + axis * 0.226 * 1.79
    _orient(tracks, k, "Flail", axis)
    _orient(tracks, k, "Chain", np.array([0.0, -1.0, 0.0]))


def _props(actor, pose, world):
    # The weapon tip can dominate the measured extent. Include it in the
    # rigid hand group instead of letting the fingers chase the tip.
    props = []
    hands = [actor.names[s + "Hand"] for s in ("Right", "Left")]
    for (name, path), scale in pose.items():
        if (
            path != "scale"
            or not np.any(scale)
            or name not in ("Flail", "Sword", "Hatchet", "Shield", "Chain")
        ):
            continue
        p = pose[name, "translation"]
        base = pose["Flail", "translation"] if name == "Chain" else p
        joint = min(hands, key=lambda i: np.linalg.norm(world[i, :3, 3] - base))
        if name == "Shield" and np.linalg.norm(world[joint, :3, 3] - base) > 0.2:
            joint = actor.names["Spine"]
        mesh = actor.a.meshes[actor.nodes[actor.names[name]].mesh]
        local = actor.get(mesh.primitives[0].attributes.POSITION)
        # Keep a sample at each extremum even on the thin blade.
        subset = np.unique(np.rint(local * 23), axis=0, return_index=True)[1]
        points = p + Rotation.from_quat(pose[name, "rotation"]).apply(
            local[subset] * scale
        )
        props.append((name, joint, points - world[joint, :3, 3]))
    return props


def _solve(actor, bank, pose, target, limits):
    ids, parents, zoom, influence, weights, bones, coords = _prepare(actor, bank)
    boundary, support = target
    directions = boundary[:, 2].astype(int)
    boundary[:, 2] *= 512
    world = actor.transforms(pose)
    basis = world[parents[0], :3, :3]
    props = _props(actor, pose, world)
    extra = []
    for _, joint, points in props:
        indices = {joint}
        while joint in actor.ids:
            joint = next(
                i for i, node in enumerate(actor.nodes) if joint in node.children
            )
            indices.add(joint)
        extra.append(np.tile(np.isin(ids, list(indices)), (len(points), 1)))
    affects = np.vstack([influence, *extra])
    root = ("Hips", "translation")
    turns = [(name, "rotation") for name in JOINTS]
    original = Rotation.from_quat([pose[t] for t in turns])
    theta = np.zeros(len(limits))
    if limits[1] > 50:
        # Some climbing rows change their vertical origin at the lip of
        # the wall. Align their centres before searching for nearby limbs.
        skin = (world[actor.ids] @ actor.inv)[bones, :3]
        body = np.einsum("vijk,vi,vk->vj", skin, weights, coords)
        points = np.vstack([body, *[p + world[j, :3, 3] for _, j, p in props]]) * zoom
        shift = np.linalg.lstsq(
            NORMALS, support - (NORMALS @ points.T).max(1), rcond=None
        )[0]
        theta[:3] = np.clip(shift, -limits[:3], limits[:3])
    reg = 25 / limits**2
    for _ in range(7):
        params = dict(pose)
        params[root] = pose[root] + np.linalg.solve(basis, theta[:3] / zoom)
        params.update(
            zip(
                turns,
                (Rotation.from_rotvec(theta[3:].reshape(-1, 3)) * original).as_quat(),
            )
        )
        M = actor.transforms(params)
        skin = (M[actor.ids] @ actor.inv)[bones, :3]
        body = np.einsum("vijk,vi,vk->vj", skin, weights, coords)
        points = np.vstack([body, *[p + M[j, :3, 3] for _, j, p in props]]) * zoom
        # The silhouette support equations constrain outward movement.
        # Nearest surface matches recover the concavities between limbs.
        extreme = (NORMALS @ points.T).argmax(1)
        projection = np.empty((16, len(points), 3))
        projection[:, :, :2] = points @ PROJ.transpose(0, 2, 1)
        projection[:, :, 2] = np.arange(16)[:, None] * 512
        projection = projection.reshape(-1, 3)
        distance, nearest = cKDTree(projection).query(boundary)
        valid = distance > 1.3
        residual = boundary[valid, :2] - projection[nearest[valid], :2]
        directions3 = np.einsum(
            "ij,ijk->ik", residual / distance[valid, None], PROJ[directions[valid]]
        )
        idx = np.r_[extreme, nearest[valid] % len(points)]
        normals = np.vstack([NORMALS, directions3])
        error = np.r_[
            support - (NORMALS * points[extreme]).sum(1), distance[valid] - 0.8
        ]
        pivots = points.copy()
        offset = len(body)
        for _, j, p in props:
            pivots[offset : offset + len(p)] = M[j, :3, 3] * zoom
            offset += len(p)
        lever = pivots[idx, None] - M[ids, :3, 3] * zoom
        jacobian = np.cross(lever, normals[:, None]) * affects[idx, :, None]
        axes = M[parents, :3, :3]
        axes /= np.linalg.norm(axes, axis=1, keepdims=True)
        J = np.column_stack(
            [normals, np.einsum("ijk,jkl->ijl", jacobian, axes).reshape(len(idx), -1)]
        )
        J[len(extreme) :] *= 0.72
        error[len(extreme) :] *= 0.72
        step = np.linalg.solve(J.T @ J + np.diag(reg), J.T @ error - reg * theta)
        theta = np.clip(theta + 0.62 * step, -limits, limits)
    return theta, props


def _vault(actor, tracks, k, action, world):
    # Measured turn corrections from the azimuth of the painted shield
    # across the sixteen views. Keep the grip and back attachments rigid
    # through the change of facing over the parapet.
    degrees = (
        [0, 5, 8, 10, -34, -115, -174, -130, -81, -12, 0]
        if "WallUp" in action
        else [0, -50, -45, -106, -154, -10, 94, 77, 47, 37, 22, 180]
    )
    turn = Rotation.from_euler("y", degrees[k], degrees=True)
    hip = actor.names["Hips"]
    parent = next(i for i, node in enumerate(actor.nodes) if hip in node.children)
    basis = world[parent, :3, :3]
    basis = Rotation.from_matrix(basis / np.linalg.norm(basis[:, 0]))
    q = tracks["Hips", "rotation"][k]
    q[:] = (basis.inv() * turn * basis * Rotation.from_quat(q)).as_quat()
    for name in ("Shield", "Flail", "Chain"):
        pos = tracks[name, "translation"][k]
        origin = world[hip, :3, 3]
        pos[:] = origin + turn.apply(pos - origin)
        q = tracks[name, "rotation"][k]
        q[:] = (turn * Rotation.from_quat(q)).as_quat()


def repair(bank, action, actor, tracks):
    if bank not in ("WillScarlet", "LadyMarian", "Stuteley"):
        return
    selected = any(token in action for token in _ACTIONS)
    if bank == "LadyMarian":
        selected |= "Crouched" in action or action in (
            "StandingUp",
            "FallingBackSword",
            "FallingInHole",
        )
    elif bank == "Stuteley":
        selected |= (
            "WalkingCrouched" in action
            or action.startswith(("BeingLifted", "BeingDropped"))
            or action
            in ("WaitingCrouched", "FallingBackSword", "StandingUp", "FallingInHole")
        )
    else:
        selected |= action == "ThrowingStone"
    if not selected:
        return
    clip = next(c for c in actor.a.animations if c.name == action)
    count = len(clip.extras["frames"])
    moving = (
        "Climbing" in action
        or "Rolling" in action
        or "Standing" in action
        or "Jumping" in action
    )
    root_limits = [14, 22, 18] if moving else [3.8, 2.4, 4.0]
    if "Crenel" in action:
        root_limits = [20.0, 94.0, 20.0]
    angle = 0.58 if moving else 0.34
    limits = np.r_[
        root_limits,
        np.repeat([angle, 0.25, 0.22, 0.21, 0.43, 0.45, 0.43, 0.45, angle, angle], 3),
    ]
    _, parents, zoom, *_ = _prepare(actor, bank)
    basis = actor.transforms()[parents[0], :3, :3]
    corrections = []
    poses = []
    for k in range(count):
        ref = _reference(bank, clip.extras["actionId"], k)
        if ref is None:
            return
        if bank == "WillScarlet" and action.endswith("Crenel"):
            _vault(
                actor,
                tracks,
                k,
                action,
                actor.transforms({key: v[k] for key, v in tracks.items()}),
            )
        if "Shield" in action:
            world = actor.transforms({key: v[k] for key, v in tracks.items()})
            _guard(action, actor, tracks, k, world, zoom)
        pose = {key: v[k].copy() for key, v in tracks.items()}
        theta, props = _solve(actor, bank, pose, ref, limits)
        corrections.append(theta)
        poses.append((pose, props))
    delta = gaussian_filter1d(
        np.array(corrections),
        0.45,
        axis=0,
        mode="wrap" if clip.extras["loop"] else "nearest",
    )
    if "Crenel" in action:
        # Never blur a large change of anchor across adjacent source rows.
        delta[:, :3] = np.array(corrections)[:, :3]
    tracks["Hips", "translation"][:count] += np.linalg.solve(
        basis, delta[:, :3].T / zoom
    ).T
    for j, name in enumerate(JOINTS):
        q = tracks[name, "rotation"]
        q[:count] = (
            Rotation.from_rotvec(delta[:, 3 + 3 * j : 6 + 3 * j])
            * Rotation.from_quat(q[:count])
        ).as_quat()
    for k, (pose, props) in enumerate(poses):
        old = actor.transforms(pose)
        new = actor.transforms({key: v[k] for key, v in tracks.items()})
        for name, joint, _ in props:
            pos = tracks[name, "translation"][k]
            if joint == actor.names["Spine"]:
                rot = Rotation.from_matrix(
                    new[joint, :3, :3] @ np.linalg.inv(old[joint, :3, :3])
                )
                pos[:] = new[joint, :3, 3] + rot.apply(pos - old[joint, :3, 3])
                q = tracks[name, "rotation"][k]
                q[:] = (rot * Rotation.from_quat(q)).as_quat()
            else:
                pos += new[joint, :3, 3] - old[joint, :3, 3]
