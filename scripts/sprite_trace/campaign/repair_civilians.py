"""Refine civilian joint rotations from the 16 silhouette views of each pose."""

import os
from functools import lru_cache
from pathlib import Path

import numpy as np
from batches import height
from fidelity import embedded_frames, load
from scipy.ndimage import binary_erosion, gaussian_filter1d
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

ROOT = Path(__file__).resolve().parents[3] / "output"
ASSETS = Path(os.environ.get("CAST_VIEWER", ROOT / "cast/CastViewer")) / "assets"
ANGLE = (8 - np.arange(16)) * np.pi / 8
C, S = np.cos(ANGLE), np.sin(ANGLE)
SP, CP = np.sin(np.deg2rad(33)), np.cos(np.deg2rad(33))
PROJ = np.stack([np.c_[C, C * 0, S], np.c_[-SP * S, np.full(16, -CP), SP * C]], axis=1)
PHI = np.arange(16) * np.pi / 8
AXES = np.c_[np.cos(PHI), np.sin(PHI)]
NORMALS = (AXES @ PROJ).reshape(-1, 3)
JOINTS = (
    "Hips",
    "Spine02",
    "Spine",
    "neck",
    "LeftArm",
    "LeftForeArm",
    "RightArm",
    "RightForeArm",
    "LeftUpLeg",
    "RightUpLeg",
)


@lru_cache(maxsize=1)
def _prepare(actor, bank):
    parents = {child: i for i, n in enumerate(actor.nodes) for child in n.children}
    ids = np.array([actor.names[name] for name in JOINTS])
    bind = actor.skin(actor.transforms())
    zoom = height(bank) / np.ptp(bind[:, 1])
    # Even spacing avoids bias from heavily tessellated faces or hair.
    samples = np.unique(np.rint(bind * zoom / 2.5), axis=0, return_index=True)[1]
    influence = np.zeros((len(actor.nodes), len(ids)))
    for i in actor.ids:
        ancestor = i
        while ancestor in parents:
            influence[i] += ids == ancestor
            ancestor = parents[ancestor]
    weights = actor.w[samples]
    bones = actor.j[samples]
    affects = np.einsum("ij,ijk->ik", weights, influence[np.array(actor.ids)[bones]])
    return (
        ids,
        np.array([parents[i] for i in ids]),
        zoom,
        affects,
        weights,
        bones,
        actor.coords[samples],
    )


def _reference(bank, key, k):
    boundaries, supports = [], []
    for d, row in enumerate(embedded_frames(ASSETS, bank, key)):
        x, y = row[k][:2]
        mask = load((ASSETS, bank, key, d, k, x, y))[1]
        v, u = np.nonzero(mask & ~binary_erosion(mask))
        if not len(u):
            return None
        points = np.c_[u + x + 0.5, v + y + 0.5]
        supports.append((points @ AXES.T).max(0))
        boundaries.append(np.c_[points[::2], np.full(len(points[::2]), d)])
    return np.concatenate(boundaries), np.ravel(supports)


def _fit(actor, bank, pose, target, limits):
    ids, parents, zoom, affects, weights, bones, coords = _prepare(actor, bank)
    boundary, support = target
    d = boundary[:, 2].astype(int)
    # A dummy dimension keeps nearest-neighbor searches within each camera.
    boundary[:, 2] *= 512
    theta = np.zeros(len(limits))
    root = ("Hips", "translation")
    turns = [(name, "rotation") for name in JOINTS]
    original = Rotation.from_quat([pose[t] for t in turns])
    basis = actor.transforms(pose)[parents[0], :3, :3]
    for _ in range(6):
        params = dict(pose)
        params[root] = pose[root] + np.linalg.solve(basis, theta[:3] / zoom)
        q = (Rotation.from_rotvec(theta[3:].reshape(-1, 3)) * original).as_quat()
        params.update(zip(turns, q))
        M = actor.transforms(params)
        skin = (M[actor.ids] @ actor.inv)[bones, :3]
        p = np.einsum("vijk,vi,vk->vj", skin, weights, coords) * zoom
        # Constrain the outer profile and recover concavities between limbs.
        extremes = (NORMALS @ p.T).argmax(1)
        projected = np.empty((16, len(p), 3))
        projected[:, :, :2] = p @ PROJ.transpose(0, 2, 1)
        projected[:, :, 2] = np.arange(16)[:, None] * 512
        dist, nearest = cKDTree(projected.reshape(-1, 3)).query(boundary)
        take = dist > 1.6
        delta = boundary[take, :2] - projected.reshape(-1, 3)[nearest[take], :2]
        g = np.einsum("ij,ijk->ik", delta / dist[take, None], PROJ[d[take]])
        sample = np.r_[extremes, nearest[take] % len(p)]
        gradients = np.vstack((NORMALS, g))
        residual = np.r_[support - (NORMALS * p[extremes]).sum(1), dist[take] - 1.0]
        lever = p[sample, None] - M[ids, :3, 3] * zoom
        torque = np.cross(lever, gradients[:, None]) * affects[sample, :, None]
        axes = M[parents, :3, :3]
        axes /= np.linalg.norm(axes, axis=1, keepdims=True)
        jac = np.einsum("ijk,jkl->ijl", torque, axes)
        J = np.column_stack((gradients, jac.reshape(len(sample), -1)))
        J[len(extremes) :] *= 0.55
        residual[len(extremes) :] *= 0.55
        reg = 30 / limits**2
        step = np.linalg.solve(J.T @ J + np.diag(reg), J.T @ residual - reg * theta)
        theta = np.clip(theta + 0.62 * step, -limits, limits)
    return theta


def fit_body(bank, action, actor, tracks):
    """Apply a bounded contour fit to one humanoid clip without equipment."""
    clip = next(c for c in actor.a.animations if c.name == action)
    count = len(clip.extras["frames"])
    moving = "Ladder" in action or action.startswith(
        ("Being", "Falling", "Rolling", "Standing", "Dying")
    )
    root = [5.0, 4.0, 5.0] if moving else [1.4, 0.45, 1.4]
    legs = 0.12 if moving else 0.025
    limits = np.r_[
        root,
        np.repeat(
            [
                0.15 if moving else 0.04,
                0.125,
                0.09,
                0.11,
                0.32,
                0.32,
                0.32,
                0.32,
                legs,
                legs,
            ],
            3,
        ),
    ]
    result = []
    for k in range(count):
        ref = _reference(bank, clip.extras["actionId"], k)
        pose = {name: track[k] for name, track in tracks.items()}
        result.append(
            _fit(actor, bank, pose, ref, limits) if ref else np.zeros(len(limits))
        )
    values = gaussian_filter1d(
        np.array(result),
        0.72,
        axis=0,
        mode="wrap" if clip.extras["loop"] else "nearest",
    )
    _, parents, zoom, *_ = _prepare(actor, bank)
    basis = actor.transforms()[parents[0], :3, :3]
    tracks["Hips", "translation"][:count] += np.linalg.solve(
        basis, values[:, :3].T / zoom
    ).T
    for i, name in enumerate(JOINTS):
        track = tracks[name, "rotation"]
        delta = Rotation.from_rotvec(values[:, 3 + i * 3 : 6 + i * 3])
        track[:count] = (delta * Rotation.from_quat(track[:count])).as_quat()


def _ladder_seed(actor, action, tracks, count):
    """Civilian top-of-ladder transitions start or end standing, unlike PCs."""
    down = action == "TransitionWaitingCrouchedClimbingLadderDown"
    if not down and action != "TransitionClimbingLadderUpWaitingCrouched":
        return
    if count != (9 if down else 8):
        return
    rest = next(c for c in actor.a.animations if c.name == "WaitingUpright")
    for channel in rest.channels:
        key = actor.nodes[channel.target.node].name, channel.target.path
        if key not in tracks:
            continue
        track = tracks[key]
        start = actor.get(rest.samplers[channel.sampler].output)[0]
        # The source actor drops into a crouch before stepping over the lip.
        # Frame 4 of descent corresponds to frame 3 of the return.
        ordered = track[:count] if down else track[:count][::-1]
        keys = np.vstack((start, ordered.copy()))
        source = (
            [0, 0.39, 0.87, 1.08, 2.0, 3.9, 6, 8, 9]
            if down
            else [0, 0.45, 0.96, 1.9, 3.8, 5.2, 6.7, 8]
        )
        if key[1] == "rotation":
            from scipy.spatial.transform import Slerp

            ordered[:] = Slerp(np.arange(len(keys)), Rotation.from_quat(keys))(
                source
            ).as_quat()
        else:
            for axis, values in enumerate(keys.T):
                ordered[:, axis] = np.interp(source, np.arange(len(keys)), values)


def _kneel(actor, tracks, action):
    """The poor man's left foot plants ahead while only his right knee drops."""
    # The source side and rear views disambiguate the leg. Apply these
    # rotations in world space so the existing hip motion remains intact.
    n = len(tracks["Hips", "translation"]) - 1
    for k in range(n):
        blend = 1.0 if action == "Sitting" else k / max(1, n - 1)
        if action.startswith("TransitionSitting"):
            blend = 1.0 - blend
        world = actor.transforms({t: v[k] for t, v in tracks.items()})
        hip = actor.names["Hips"]
        parent = world[hip, :3, :3]
        for name, angle in (("LeftUpLeg", -86), ("LeftLeg", -75), ("LeftFoot", -140)):
            i = actor.names[name]
            desired = (
                Rotation.from_euler("x", blend * angle, degrees=True).as_matrix()
                @ world[i, :3, :3]
            )
            tracks[name, "rotation"][k] = Rotation.from_matrix(
                np.linalg.solve(parent, desired)
            ).as_quat()
            parent = desired
        tracks["Hips", "translation"][k] += blend * np.array([1.5, -5.0, -4.0])
        desired = (
            Rotation.from_euler("x", blend * 18, degrees=True).as_matrix()
            @ world[actor.names["Spine02"], :3, :3]
        )
        tracks["Spine02", "rotation"][k] = Rotation.from_matrix(
            np.linalg.solve(world[hip, :3, :3], desired)
        ).as_quat()


def repair(bank, action, actor, tracks):
    if bank == "ManCivilianPoor" and "Sitting" in action:
        _kneel(actor, tracks, action)
    _ladder_seed(actor, action, tracks, len(tracks["Hips", "translation"]) - 1)
    fit_body(bank, action, actor, tracks)
