"""Estimate shaft axes and mace heads from independent sprite projections."""

import json
import os
from functools import lru_cache
from pathlib import Path

import numpy as np
from scipy import ndimage as ndi
from scipy.spatial.transform import Rotation

from batches import height
from fidelity import embedded_frames, load


def camera(direction):
    theta = (8 - direction) * np.pi / 8
    c, s = np.cos(theta), np.sin(theta)
    return [[c, 0, s], [-0.544639 * s, -0.838671, 0.544639 * c]]


P = np.array([camera(d) for d in range(16)])


def unit(x):
    return x / np.maximum(1e-8, np.linalg.norm(x, axis=-1, keepdims=True))


@lru_cache(maxsize=1)
def inputs():
    root = Path(
        os.environ.get(
            "CAST_STAFF_SOURCE", Path(__file__).resolve().parents[3] / "output/cast"
        )
    )
    roster = root / "work/roster.json"
    if not roster.exists():
        roster = root / "roster.json"
    return root / "CastViewer/assets", json.loads(roster.read_bytes())


def images(bank, action, frame):
    root, catalog = inputs()
    key = catalog[bank]["actions"][action]["id"]
    for d, row in enumerate(embedded_frames(root, bank, key)[:16]):
        x, y = row[frame][:2]
        rgba, mask = load((root, bank, key, d, frame, x, y))
        yield np.array([x + 0.5, y + 0.5]), rgba, mask


def line_pixels(mask, origin, rng, *, prefer_span=False):
    """Estimate a 2D staff line after removing wide silhouette regions."""
    body = ndi.binary_erosion(mask, iterations=2)
    thin = mask & ~ndi.binary_dilation(body, iterations=3)
    p = np.argwhere(thin)[:, ::-1] + origin
    if len(p) < 10:
        return None
    a, b = p[rng.integers(len(p), size=(2, 260 if prefer_span else 60))]
    n = unit((a - b)[:, ::-1] * [1, -1])
    offset = (a * n).sum(1)
    votes = np.abs(n @ p.T - offset[:, None]) < (1.24 if prefer_span else 1.65)
    if prefer_span:
        # A nearby bow and its string can outvote a long, partly hidden
        # staff. Reward support extending across both sides of the body.
        t = (n[:, ::-1] * [1, -1]) @ p.T
        span = np.where(votes, t, -np.inf).max(1) - np.where(votes, t, np.inf).min(1)
        quality = votes.sum(1) * np.maximum(0, span - 6)
        best = np.argmax(quality * (np.linalg.norm(a - b, axis=1) > 8))
    else:
        best = np.argmax(votes.sum(1) * (np.linalg.norm(a - b, axis=1) > 7))
    selected = p[votes[best]]
    for _ in range(2):
        if len(selected) < 10:
            return None
        center = selected.mean(0)
        _, _, axes = np.linalg.svd(selected - center, full_matrices=False)
        selected = p[np.abs((p - center) @ axes[1]) < 1.6]
    if len(selected) < 10:
        return None
    ends = (selected - center) @ axes[0]
    return (
        axes[1],
        center @ axes[1],
        len(selected),
        center + np.outer([ends.min(), ends.max()], axes[0]),
    )


def shaft(views, length, *, projection=P, prefer_span=False):
    """Intersect camera planes robustly, then locate the ends along their line."""
    found = []
    rng = np.random.default_rng(16)
    masks = []
    for d, (origin, _, mask) in enumerate(views):
        masks.append((origin, ndi.binary_dilation(mask)))
        line = line_pixels(mask, origin, rng, prefer_span=prefer_span)
        if line is not None:
            n, offset, count, ends = line
            found.append((d, n @ projection[d], offset, count, ends))
    if len(found) < 5:
        return None
    ds, normals, distances, weights, ends = map(np.array, zip(*found))
    i, j = np.triu_indices(len(found), 1)
    cross = np.cross(normals[i], normals[j])
    ok = np.linalg.norm(cross, axis=1) > 0.27
    if not ok.any():
        return None
    u = unit(cross[ok])
    a = np.stack((normals[i[ok]], normals[j[ok]], u), axis=1)
    b = np.column_stack((distances[i[ok]], distances[j[ok]], np.zeros(len(u))))
    p = np.linalg.solve(a, b[..., None])[..., 0]
    ref = np.array([0, 0.48 * length, 0])
    p += ((ref - p) * u).sum(1)[:, None] * u
    err = np.abs(p @ normals.T - distances) + 0.32 * length * np.abs(u @ normals.T)
    best = np.argmax((1 / (1 + (err / 2.5) ** 2)) @ weights)
    u, p = u[best], p[best]
    for width in [4, 2.5, 1.8]:
        err = np.abs(normals @ p - distances) + 0.32 * length * np.abs(normals @ u)
        w = weights / (1 + (err / width) ** 2)
        _, _, axes = np.linalg.svd(normals * w[:, None], full_matrices=False)
        u = axes[-1]
        A = normals * w[:, None]
        p = np.linalg.lstsq(
            np.vstack((A, 100 * u)), np.r_[distances * w, 100 * ref.dot(u)], rcond=None
        )[0]
    if (err < 3).sum() < 5:
        return None
    slopes = projection[ds] @ u
    t = ((ends - (projection[ds] @ p)[:, None, :]) * slopes[:, None, :]).sum(2)
    t /= np.maximum((slopes**2).sum(1)[:, None], 0.01)
    good = (err < 3) & (np.linalg.norm(slopes, axis=1) > 0.6)
    if good.sum() < 4:
        return None
    # Each view can lose a different end to occlusion or clipping.
    lo, hi = np.percentile(t[good].min(1), 25), np.percentile(t[good].max(1), 75)
    if not 0.65 * length < hi - lo < 1.30 * length:
        return None
    center = p + (lo + hi) * 0.5 * u
    segment = center + np.linspace(-0.46, 0.46, 31)[:, None] * (hi - lo) * u
    visible = []
    for d, (origin, mask) in enumerate(masks):
        x, y = np.rint(segment @ projection[d].T - origin).astype(int).T
        valid = (x >= 0) & (x < mask.shape[1]) & (y >= 0) & (y < mask.shape[0])
        visible.append(mask[y[valid], x[valid]].sum() / len(segment))
    if np.mean(visible) < 0.77:
        return None
    return center, u, hi - lo


def silver(views):
    """Triangulate the pale metal mace head; require support in five views."""
    hits = []
    for d, (origin, rgb, mask) in enumerate(views):
        r, g, b = rgb[:, :, :3].astype(float).transpose(2, 0, 1)
        candidate = mask & (b > 75) & (r - b < 53) & (g - b < 41)
        pts = np.argwhere(candidate)[:, ::-1] + origin
        if not len(pts):
            continue
        hits.append((d, np.median(pts, axis=0)))
    if len(hits) < 5:
        return None
    directions, xy = map(np.array, zip(*hits))
    a = P[directions]
    weights = np.ones(len(a))
    for width in [6, 3, 2, 1.5]:
        p = np.linalg.lstsq(
            (weights[:, None, None] * a).reshape(-1, 3),
            (weights[:, None] * xy).ravel(),
            rcond=None,
        )[0]
        residual = np.linalg.norm(a @ p - xy, axis=1)
        weights = 1 / (1 + (residual / width) ** 2)
    if (residual < 1.9).sum() < 5:
        return None
    return p


def contacts(views, center, axis, length):
    """Hands widen the thin shaft in many directions at once."""
    samples = np.linspace(-0.41, 0.41, 61) * length
    probes = center + samples[:, None] * axis
    confidence = np.zeros(len(samples))
    for d, (origin, _, mask) in enumerate(views):
        slope = P[d] @ axis
        if np.linalg.norm(slope) < 0.45:
            continue
        normal = unit(slope[::-1] * [1, -1])
        offsets = np.outer([-1.9, 1.9], normal)
        pixels = probes @ P[d].T - origin
        xy = (pixels[:, None, :] + offsets).reshape(-1, 2)
        cover = ndi.map_coordinates(mask.astype(float), xy.T[::-1], order=1)
        confidence += cover.reshape(-1, 2).mean(1)
    return samples, confidence


def grasp(bank, action, frame, count):
    if any(
        w in action
        for w in (
            "Dying",
            "Falling",
            "Dead",
            "Unconscious",
            "Carried",
            "Lifted",
            "Dropped",
            "Rolling",
            "Net",
        )
    ):
        return ()
    if bank == "LittleJohn":
        if action in ("TransitionRaisingSword", "TransitionLoweringSword"):
            k = frame if action == "TransitionRaisingSword" else count - 1 - frame
            return () if k == 0 else ("Right",) if k < 7 else ("Right", "Left")
        if action == "UsingLever":
            return ("Right",)
        if action == "Provoking" or action == "ExtractingArrowSword":
            return ("Right",)
        if not any(w in action for w in ("Smalltalk", "Sword", "HittingTarget")):
            return ()
    if "StandingUp" in action and frame < count // 2:
        return ()
    if "Ladder" in action:
        return ()
    return ("Right", "Left")


def equip_points(views, base, axis, length, shoulders, palms, reach):
    """Choose occupied intervals, retaining hand separation and arm reach."""
    t, density = contacts(views, base, axis, length)
    p = base + np.outer(t, axis)
    delta = np.linalg.norm(p[None] - shoulders[:, None], axis=2)
    error = np.linalg.norm(p[None] - palms[:, None], axis=2)
    cost = (
        0.009 * error**2
        + 0.14 * np.maximum(delta - reach[:, None], 0) ** 2
        - 1.4 * ndi.gaussian_filter1d(density, 1)
    )
    if len(shoulders) == 1:
        return p[[np.argmin(cost[0])]]
    gap = abs(t[None] - t[:, None])
    total = cost[0][:, None] + cost[1][None] + 0.10 * (gap - 0.245 * length) ** 2
    ij = np.unravel_index(total.argmin(), total.shape)
    return p[list(ij)]


def mace_grip(views, tip, shoulder, hand, reach, length, previous):
    """Search possible handle directions for a supported path to the hand."""
    i = np.arange(256)
    y = (i + 0.5) / 128 - 1
    r = np.sqrt(1 - y * y)
    phi = i * 2.39996323
    axes = np.column_stack((r * np.cos(phi), y, r * np.sin(phi)))
    grips = tip - axes * length
    probes = (
        tip
        - axes[:, None, :]
        * np.array([0.32, 0.52, 0.72, 1.0, 1.18])[None, :, None]
        * length
    )
    score = np.zeros(len(axes))
    for d, (origin, _, mask) in enumerate(views):
        xy = probes @ P[d].T - origin
        hit = ndi.map_coordinates(
            mask.astype(float), xy.transpose(2, 0, 1)[::-1], order=1
        )
        score += hit.mean(1)
    score -= 0.016 * np.linalg.norm(grips - hand, axis=1) ** 2
    score -= 0.25 * np.maximum(np.linalg.norm(grips - shoulder, axis=1) - reach, 0) ** 2
    score += 0.5 * (axes @ previous)
    axis = unit(np.exp(3 * (score - score.max())) @ axes)
    return tip - axis * length, axis


def reach_grips(actor, tracks, k, world, bind, sides, reach, targets, h):
    """Lean toward distant targets, then move the shaft minimally into reach."""
    from armfit import arm_pose

    shoulder_ids = [actor.names[s + "Arm"] for s in sides]
    pivot = world[actor.names["Spine02"], :3, 3]
    starts = world[shoulder_ids, :3, 3]
    Q = np.eye(3)
    for _ in range(6):
        rel = (starts - pivot) @ Q.T
        vec = targets - pivot - rel
        excess = np.maximum(0, np.linalg.norm(vec, axis=1) - reach)
        if not np.any(excess):
            break
        grad = np.cross(rel, unit(vec))
        rv = np.linalg.solve(grad.T @ grad + 0.035 * np.eye(3), grad.T @ excess)
        Q = (
            Rotation.from_rotvec(
                rv * min(1, 0.16 / (np.linalg.norm(rv) + 1e-8))
            ).as_matrix()
            @ Q
        )
    if np.linalg.norm(Q - np.eye(3)) > 0.0001:
        # Keep the world-space target fixed when the torso changes.
        parent = world[actor.names["Hips"], :3, :3]
        local = np.linalg.solve(parent, Q @ world[actor.names["Spine02"], :3, :3])
        tracks["Spine02", "rotation"][k] = Rotation.from_matrix(local).as_quat()
        world = actor.transforms({key: vals[k] for key, vals in tracks.items()})
    offset = np.zeros(3)
    for _ in range(5):
        for i, j in enumerate(shoulder_ids):
            v = targets[i] + offset - world[j, :3, 3]
            offset -= unit(v) * max(0, np.linalg.norm(v) - reach[i])
    for s, target in zip(sides, targets + offset):
        elbow = world[actor.names[s + "ForeArm"], :3, 3]
        shoulder = world[actor.names[s + "Arm"], :3, 3]
        wrist = world[actor.names[s + "Hand"], :3, 3]
        outward = 1 if s == "Left" else -1
        pole = (
            elbow
            - 0.5 * (shoulder + wrist)
            + h * np.array([0.09 * outward, -0.135, -0.075])
        )
        patch = arm_pose(actor, world, bind, h, s, target, pole)
        for (index, path), matrix in patch.items():
            tracks[actor.nodes[index].name, path][k] = Rotation.from_matrix(
                matrix
            ).as_quat()
    return offset


@lru_cache(maxsize=3)
def rig(actor):
    bind = actor.transforms()
    return bind, np.ptp(actor.skin(bind)[:, 1])


def repair(bank, action, actor, tracks):
    node = {"LittleJohn": "Staff", "MerryManStaff": "Pole", "Friar Tuck": "Mace"}[bank]
    count = inputs()[1][bank]["actions"][action]["poses"]
    bind, h = rig(actor)
    zoom = height(bank) / h
    prev = np.array([0.0, 1.0, 0.0])
    if node == "Mace" and (node, "scale") not in tracks:
        return
    if (node, "scale") not in tracks:
        tracks[node, "translation"] = np.zeros((count + 1, 3), "f")
        tracks[node, "rotation"] = np.tile(np.array([0, 0, 0, 1], "f"), (count + 1, 1))
        tracks[node, "scale"] = np.zeros((count + 1, 3), "f")
    for k in range(count):
        views = list(images(bank, action, k))
        world = actor.transforms({key: vals[k] for key, vals in tracks.items()})
        sides = ("Right",) if node == "Mace" else grasp(bank, action, k, count)
        shoulders, hands, reach = [], [], []
        for side in sides:
            a, e, w = [
                world[actor.names[side + x], :3, 3] for x in ("Arm", "ForeArm", "Hand")
            ]
            shoulders.append(a)
            hands.append(w + unit(w - e) * 0.032 * h)
            reach.append(np.linalg.norm(e - a) + np.linalg.norm(w - e) + 0.030 * h)
        reach = np.array(reach)
        if node == "Mace":
            if action in ("TransitionRaisingSword", "TransitionLoweringSword"):
                idx = k if action == "TransitionRaisingSword" else count - 1 - k
                if idx < 2:
                    tracks[node, "scale"][k] = 0
                    continue
            tip = silver(views)
            if tip is None:
                continue
            grip, axis = mace_grip(
                views,
                tip,
                shoulders[0] * zoom,
                hands[0] * zoom,
                reach[0] * zoom,
                0.185 * height(bank),
                prev,
            )
            pos = grip / zoom
            targets = np.array([pos])
        else:
            length = (1.16 if node == "Staff" else 1.10) * height(bank)
            result = shaft(views, length)
            if result is None:
                if "Cape" in action or "Hidden" in action:
                    tracks[node, "scale"][k] = 0
                continue
            center, axis, _ = result
            if prev @ axis < 0:
                axis = -axis
            pos = center / zoom
            # Keep shaft length constant even when an end disappears behind a leg.
            size = 79 if node == "Staff" else 66
            tracks[node, "scale"][k] = [1, size / length, 1]
            if sides:
                targets = (
                    equip_points(
                        views,
                        center,
                        axis,
                        size,
                        np.array(shoulders) * zoom,
                        np.array(hands) * zoom,
                        reach * zoom,
                    )
                    / zoom
                )
        if sides:
            pos += reach_grips(actor, tracks, k, world, bind, sides, reach, targets, h)
        prev = axis
        tracks[node, "translation"][k] = pos
        tracks[node, "rotation"][k] = Rotation.align_vectors(axis, [0.0, 1.0, 0.0])[
            0
        ].as_quat()
    loop = next(c for c in actor.a.animations if c.name == action).extras["loop"]
    for (name, path), values in tracks.items():
        if name == node or name == "Spine02" or name.endswith(("Arm", "Hand")):
            if path == "rotation":
                for i in range(1, count):
                    if values[i - 1] @ values[i] < 0:
                        values[i] *= -1
            values[-1] = values[0 if loop else -2]
