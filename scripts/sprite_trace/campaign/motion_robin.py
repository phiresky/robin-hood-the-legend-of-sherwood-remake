"""Fit Robin's tumbles and airborne poses in native sprite coordinates."""

import numpy as np
from scipy.ndimage import distance_transform_edt
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

from fidelity import embedded_frames, load
from refine_guards import JOINTS, jacobian, setup
from repair_civilians import ASSETS, PROJ, _prepare


def select(bank, actions):
    targets = {
        a
        for a in actions
        if a != "JumpingLongSword"
        and any(
            s in a
            for s in (
                "Rolling",
                "OnShoulders",
                "FromShoulders",
                "Jumping",
                "FallingBack",
                "FallingInHole",
                "BeingDeadFallenBack",
            )
        )
    }
    return targets if bank == "RobinHood" else set(), repair, ()


def _cloud(bank, key, k):
    # Use uncropped offsets. Robin's feet on another character's shoulders
    # are higher than his head at ground level.
    maps = []
    offsets = []
    for d, frames in enumerate(embedded_frames(ASSETS, bank, key)):
        x, y, _ = frames[k]
        rgba, mask = load((ASSETS, bank, key, d, k, x, y))
        thickness = distance_transform_edt(mask)
        shaft = (
            (rgba[:, :, 0] > 120)
            & (rgba[:, :, 1] > 90)
            & (rgba[:, :, 0] > rgba[:, :, 1])
        )
        weight = np.where(mask, np.where(thickness <= 1.5, 1.0 + shaft, 0.15), -1.6)
        maps.append(np.pad(weight, 1, constant_values=-1.6))
        offsets.append([1 - x, 1 - y])

    def vote(points):
        votes = []
        for m, p, offset in zip(maps, PROJ, offsets, strict=True):
            x, y = np.floor(points @ p.T + offset).astype(int).T
            votes.append(m[y.clip(0, m.shape[0] - 1), x.clip(0, m.shape[1] - 1)])
        votes = np.array(votes)
        return votes.mean(0), (votes > 0).sum(0)

    coarse = np.mgrid[-55:56:4, -22:150:4, -70:71:4].reshape(3, -1).T
    _, count = vote(coarse)
    grid = np.mgrid[-2:2, -2:2, -2:2].reshape(3, -1).T
    pts = (coarse[count >= 6, None] + grid).reshape(-1, 3)
    scores, count = vote(pts)
    body = pts[(count >= 14) & (scores < 0.5)]
    # A thin staff can vanish in several views behind a sleeve or collar.
    shaft = pts[scores > 0.42]
    if len(shaft) < 10:
        return body, None
    w = scores[scores > 0.42] ** 2
    pairs = np.random.default_rng(42).choice(len(shaft), (300, 2), p=w / w.sum())
    a = shaft[pairs[:, 0]]
    v = shaft[pairs[:, 1]] - a
    lengths = np.linalg.norm(v, axis=1)
    valid = lengths > 12
    if not valid.any():
        return body, None
    v = v[valid] / lengths[valid, None]
    rel = shaft[None] - a[valid, None]
    d = (rel**2).sum(2) - (rel * v[:, None]).sum(2) ** 2
    weights = w * np.exp(-d / 4)
    support = weights[weights.sum(1).argmax()]
    for _ in range(3):
        center = np.average(shaft, 0, support)
        rel = shaft - center
        axis = np.linalg.eigh((rel.T * support) @ rel)[1][:, -1]
        along = rel @ axis
        support = w * np.exp(-((rel**2).sum(1) - along**2) / 4)
    lo, hi = np.percentile(along[support > 0.07], [0, 100])
    if not 54 < hi - lo < 76:
        return body, None
    return body, (center + (hi + lo) / 2 * axis, axis)


def _register(actor, tracks, k, body, data, zoom, rolling):
    ids, parents, samples, mask, _ = data
    local = actor.j[samples]
    coords = actor.coords[samples]
    weights = actor.w[samples]
    target = cKDTree(body)
    sample = body[:: max(1, len(body) // 1200)]
    stiffness = np.repeat([3, 40, 31, 34, 32, 28, 32, 28, 24, 24, 19, 19], 3)
    if rolling:
        stiffness = stiffness * 0.56
    total = np.zeros(len(stiffness))
    parent_ids = [parents[i] for i in ids]
    root = ("Hips", "translation")
    for _ in range(13):
        M = actor.transforms({key: v[k] for key, v in tracks.items()})
        skin = (M[actor.ids] @ actor.inv)[:, :3]
        surface = np.einsum("vijk,vi,vk->vj", skin[local], weights, coords) * zoom
        pivots = M[ids, :3, 3] * zoom
        J = jacobian(surface, pivots, mask).reshape(-1, len(stiffness))
        _, outward = target.query(surface)
        delta = body[outward] - surface
        _, back = cKDTree(surface).query(sample)
        pull = np.zeros_like(surface)
        np.add.at(pull, back, sample - surface[back])
        pull /= np.maximum(1, np.bincount(back, minlength=len(surface))[:, None])
        d = delta + 0.64 * pull
        reg = stiffness**2
        step = np.linalg.solve(
            J.T @ J + np.diag(reg), J.T @ d.ravel() - 0.09 * reg * total
        )
        step *= min(
            1,
            2.4 / max(1, np.linalg.norm(step[:3])),
            0.19 / max(0.01, abs(step[3:]).max()),
        )
        total += step
        tracks[root][k] += np.linalg.solve(M[parent_ids[0], :3, :3], step[:3] / zoom)
        rotation = Rotation.from_rotvec(step[3:].reshape(-1, 3)).as_matrix()
        q = Rotation.from_matrix(
            np.linalg.solve(M[parent_ids, :3, :3], rotation @ M[ids, :3, :3])
        ).as_quat()
        for name, quat in zip(JOINTS, q, strict=True):
            tracks[name, "rotation"][k] = quat


def repair(bank, clip, actor, tracks, original):
    from repair_robin import _pose, _reach

    zoom = _prepare(actor, bank)[2]
    data = setup(actor)
    rolling = clip.name == "Rolling"
    previous = None
    if (
        clip.name.startswith("BeingDeadFallenBack")
        and ("Staff", "translation") not in tracks
    ):
        # Keep the shaft visible when the fall settles into its held frame.
        tracks["Staff", "rotation"] = np.array([[0, 0, 0, 1]] * 2, dtype="f")
        tracks["Staff", "translation"] = np.zeros((2, 3), dtype="f")
        tracks["Staff", "scale"] = np.ones((2, 3), dtype="f")
        previous = np.array([0.5, 0, -0.9])
    for k in range(len(clip.extras["frames"])):
        body, line = _cloud(bank, clip.extras["actionId"], k)
        if len(body) < 100:
            continue
        before = actor.transforms({key: v[k] for key, v in tracks.items()})
        _register(actor, tracks, k, body, data, zoom, rolling)
        after = actor.transforms({key: v[k] for key, v in tracks.items()})
        world = {node.name: after[i] for i, node in enumerate(actor.nodes)}
        if ("Bow", "translation") in tracks:
            j = actor.names["LeftHand"]
            delta = after[j, :3, 3] - before[j, :3, 3]
            for name in ("Bow", "Top string", "Bottom string", "Arrow"):
                if (name, "translation") in tracks:
                    tracks[name, "translation"][k] += delta
        if ("Staff", "translation") not in tracks:
            continue
        old = Rotation.from_quat(tracks["Staff", "rotation"][k]).as_matrix()[:, 1]
        if line is None:
            j = actor.names["Spine02"]
            tracks["Staff", "translation"][k] += after[j, :3, 3] - before[j, :3, 3]
            continue
        center, axis = line
        ref = previous if previous is not None else old
        if axis @ ref < 0:
            axis = -axis
        previous = axis
        center = center / zoom
        if rolling or clip.name.endswith("Sword"):
            hand = world["RightHand"][:3, 3]
            offset = np.clip((hand - center) @ axis, -0.45, 0.45)
            grip = _reach("Right", center + axis * offset, world, tracks, k)
            center = grip - axis * offset
        _pose(tracks, "Staff", k, center, axis)
