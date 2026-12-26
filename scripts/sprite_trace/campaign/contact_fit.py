"""Refine body silhouettes with fixed weapon observations and contact constraints."""

from functools import lru_cache

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

from repair_civilians import JOINTS, PROJ, _prepare, _reference


@lru_cache(maxsize=1)
def equipment(actor, zoom):
    out = {}
    for i, node in enumerate(actor.nodes):
        if node.mesh is None or node.skin is not None:
            continue
        model = actor.a.meshes[node.mesh]
        points = np.vstack([actor.get(p.attributes.POSITION) for p in model.primitives])
        ids = np.unique(np.rint(points * zoom / 1.8), axis=0, return_index=True)[1]
        out[i] = points[ids]
    return out


def _solve(actor, bank, pose, target, limits, planted):
    ids, parents, zoom, affects, weights, bones, coords = _prepare(actor, bank)
    boundary, _ = target
    d = boundary[:, 2].astype(int)
    boundary[:, 2] *= 512
    transforms = actor.transforms(pose)
    basis = transforms[parents[0], :3, :3]
    props = [
        v @ transforms[i, :3, :3].T + transforms[i, :3, 3]
        for i, v in equipment(actor, zoom).items()
        if np.any(transforms[i, :3, :3])
    ]
    fixed = np.vstack(props) * zoom if props else np.empty((0, 3))
    # Keep hands on tools, including both hands for polearms. A pin on
    # the end of the forearm alone would still allow the wrist to twist.
    pins = []
    for side in ("Left", "Right"):
        if props:
            hand = transforms[actor.names[side + "Hand"], :3, 3]
            elbow = transforms[actor.names[side + "ForeArm"], :3, 3]
            palm = hand + 0.20 * (hand - elbow)
            if np.linalg.norm(fixed - palm * zoom, axis=1).min() < 5:
                pins.append((side + "Hand", side + "ForeArm", 0.2))
        if planted:
            pins.append((side + "Foot", side + "Leg", 0.0))

    def contacts(m):
        return np.array(
            [
                (m[actor.names[j], :3, 3] * (1 + r) - m[actor.names[p], :3, 3] * r)
                * zoom
                for j, p, r in pins
            ]
        )

    rest = contacts(transforms)
    parent = {child: i for i, node in enumerate(actor.nodes) for child in node.children}
    links = np.zeros((len(pins), len(ids)))
    for k, (joint, _, _) in enumerate(pins):
        idx = actor.names[joint]
        while idx in parent:
            idx = parent[idx]
            links[k] += ids == idx
    theta = np.zeros(len(limits))
    root = ("Hips", "translation")
    turns = [(name, "rotation") for name in JOINTS]
    original = Rotation.from_quat([pose[t] for t in turns])
    reg = 15 / limits**2
    for _ in range(5):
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
        body = np.einsum("vijk,vi,vk->vj", skin, weights, coords) * zoom
        points = np.vstack((body, fixed))
        projected = np.empty((16, len(points), 3))
        projected[:, :, :2] = points @ PROJ.transpose(0, 2, 1)
        projected[:, :, 2] = np.arange(16)[:, None] * 512
        dist, near = cKDTree(projected.reshape(-1, 3)).query(boundary)
        # Match only contours explained by skin. Ignore distant outliers
        # and boundaries that are already covered by fixed equipment.
        ok = (near % len(points) < len(body)) & (dist > 1.3) & (dist < 17)
        sample = near[ok] % len(points)
        delta = boundary[ok, :2] - projected.reshape(-1, 3)[near[ok], :2]
        gradient = np.einsum("ij,ijk->ik", delta / dist[ok, None], PROJ[d[ok]])
        residual = np.minimum(dist[ok] - 1, 5)
        anchors = body[sample]
        influence = affects[sample]
        if pins:
            contact = contacts(M)
            anchors = np.vstack((anchors, np.repeat(contact, 3, axis=0)))
            influence = np.vstack((influence, np.repeat(links, 3, axis=0)))
            gradient = np.vstack((gradient, np.tile(np.eye(3), (len(pins), 1)) * 17))
            residual = np.r_[residual, 17 * (rest - contact).ravel()]
        lever = anchors[:, None] - M[ids, :3, 3] * zoom
        torque = np.cross(lever, gradient[:, None]) * influence[:, :, None]
        axes = M[parents, :3, :3]
        axes /= np.linalg.norm(axes, axis=1, keepdims=True)
        jac = np.einsum("ijk,jkl->ijl", torque, axes)
        J = np.column_stack((gradient, jac.reshape(len(gradient), len(ids) * 3)))
        step = np.linalg.solve(J.T @ J + np.diag(reg), J.T @ residual - reg * theta)
        theta = np.clip(theta + 0.72 * step, -limits, limits)
    return theta


def fit(bank, clip, actor, tracks):
    if (
        bank.startswith("Knight")
        or "Hidden" in clip.name
        or "Cape" in clip.name
        or not all((joint, "rotation") in tracks for joint in JOINTS)
    ):
        return
    n = len(clip.extras["frames"])
    planted = not any(
        w in clip.name
        for w in (
            "Ladder",
            "Climbing",
            "Sitting",
            "Falling",
            "Dying",
            "StandingUp",
            "Being",
            "Jump",
            "Rolling",
            "Placeholder",
            "LieDown",
        )
    )
    limits = np.r_[
        ([1.6, 0.6, 1.6] if planted else [4.0, 4.0, 4.0]),
        np.repeat(
            [
                0.065 if planted else 0.16,
                0.16,
                0.13,
                0.12,
                0.32,
                0.32,
                0.32,
                0.32,
                0.045 if planted else 0.14,
                0.045 if planted else 0.14,
            ],
            3,
        ),
    ]
    result = []
    for k in range(n):
        target = _reference(bank, clip.extras["actionId"], k)
        pose = {key: values[k] for key, values in tracks.items()}
        result.append(
            _solve(actor, bank, pose, target, limits, planted)
            if target
            else np.zeros(len(limits))
        )
    values = gaussian_filter1d(
        np.array(result),
        0.64,
        axis=0,
        mode="wrap" if clip.extras["loop"] else "nearest",
    )
    _, parents, zoom, *_ = _prepare(actor, bank)
    basis = actor.transforms()[parents[0], :3, :3]
    tracks["Hips", "translation"][:n] += np.linalg.solve(
        basis, values[:, :3].T / zoom
    ).T
    for i, name in enumerate(JOINTS):
        track = tracks[name, "rotation"]
        delta = Rotation.from_rotvec(values[:, 3 + i * 3 : 6 + i * 3])
        track[:n] = (delta * Rotation.from_quat(track[:n])).as_quat()
