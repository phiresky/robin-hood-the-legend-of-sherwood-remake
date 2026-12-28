"""Estimate a shared diffuse field on welded vertices and a UV mip grid.

Run from output/cast. All training and held-out renders use the same material,
regardless of heading or animation. Keep the high-frequency albedo in the GLB.
"""

import json
from pathlib import Path

import numpy as np
from scipy import sparse
from scipy.ndimage import binary_erosion

from carryfit import subset
from fastbake import STYLES, Fast, height
from pixel_light import resolve
from pixel_texture import _LUMA, _training
from reconstruct_color import _projector, _recolor, _replace
from reconstruct_light import grade
from reconstruct_score import _catalog, _reference, _rendered


def _samples(
    hit, ref, pred, exposure, offset, nf, interior_weighting=False, fine_tune=False
):
    # Filter by projected area, occlusion and exact visibility. Keeping the
    # native pixel values avoids mixing adjacent materials at narrow belts.
    y, x = np.nonzero((hit[:, :, 0] > 0) & (hit[:, :, 0] <= nf) & (hit[:, :, 3] > 0.22))
    mid = hit.shape[0] // 2

    def aligned(frame):
        rgb, mask, left, top = frame
        h, w = mask.shape
        i, j = y - mid - top, x - mid - left
        inside = (i >= 0) & (i < h) & (j >= 0) & (j < w)
        coords = i.clip(0, h - 1), j.clip(0, w - 1)
        inner = binary_erosion(mask) if interior_weighting else mask
        return (
            rgb[coords].astype("f"),
            inside & mask[coords],
            rgb[mask] @ _LUMA,
            inner[coords],
        )

    target, a, source_luma, interior = aligned(ref)
    current, b, model_luma, solid = aligned(pred)
    valid = a & b
    if valid.sum() < 12:
        return None
    target, current = target[valid], current[valid]
    face, u, v, cosine, shine = hit[y[valid], x[valid]].T
    # Exclude additive highlights from the gain derivative. Encourage the
    # residual to reproduce the frame's dynamic range as well as local RGB.
    light = (current - offset - exposure * shine[:, None]).clip(12, 240)
    spread = max(10, model_luma.std())
    z = ((current @ _LUMA - model_luma.mean()) / spread).clip(-2, 2)
    contrast = np.clip(source_luma.std() - spread, -22, 22)
    # Pooling reduces contrast. With fewer edge samples a smaller
    # adjustment keeps highlights from clipping on bright uniforms.
    boost = 5 if interior_weighting else 9
    # A later pass has already recovered highlights. Avoid boosting them
    # a second time when solving the smaller residuals.
    correction = 0.1 * contrast if fine_tune else contrast + boost
    error = target - current + z[:, None] * correction
    weight = cosine / (1 + shine / 40)
    if interior_weighting:
        weight = (
            cosine
            * np.where(interior[valid] & solid[valid], 1.0, 0.18).astype("f")
            / (1 + shine / 40)
        )
    return (
        face.astype("i") - 1,
        np.stack([1 - u - v, u, v], 1),
        light / 96,
        error / 96,
        weight,
    )


def _observe(bank, ras, training, lighting, interior_weighting=False, fine_tune=False):
    nf = len(ras.m.faces)
    if not np.array_equal(ras.faces[:nf], ras.m.faces):
        raise ValueError(f"{bank}: unexpected body mesh order")
    curve = lighting["curve"]
    lut = lighting.get("lut")
    transform = grade(**curve) if curve else None
    if lut is not None:
        transform = resolve(np.asarray(lut, "u1"))
    exposure = curve["exposure"] if curve else 1
    offset = np.array(curve["offset"] if curve else [0] * 3, "f")
    side = 192
    hits = np.empty((16, side, side, 5), "f")
    project = _projector().project_surface
    for name, keys in training.items():
        key = ras.clips[name].extras["actionId"]
        for k, matrix in enumerate(ras.matrices(name, max(keys) + 1)):
            if k not in keys:
                continue
            project(
                len(ras.v),
                len(ras.faces),
                ras.v.ctypes.data,
                ras.faces.ctypes.data,
                ras.bones.ctypes.data,
                ras.weights.ctypes.data,
                matrix.ctypes.data,
                ras.zoom / 2,
                side,
                hits.ctypes.data,
            )
            for d, frame in enumerate(ras.render(matrix)):
                if d % 4 == 1:
                    continue
                ref = _reference(bank, key, d, k)
                pred = _rendered(transform(frame) if transform else frame)
                obs = _samples(
                    hits[d],
                    ref,
                    pred,
                    exposure,
                    offset,
                    nf,
                    interior_weighting,
                    fine_tune,
                )
                if obs is not None:
                    yield obs


def _grid(uv, w, h):
    """Bilinear interpolation matrix on a texture mip, with wrap addressing."""
    x, y = uv.T * np.array([[w], [h]], "f") - 0.5
    i, j = np.floor(x).astype("i"), np.floor(y).astype("i")
    x, y = x - i, y - j
    columns = np.stack(
        [(i + a) % w + w * ((j + b) % h) for a in range(2) for b in range(2)], 1
    )
    values = np.stack([(1 - x) * (1 - y), (1 - x) * y, x * (1 - y), x * y], 1)
    return sparse.csr_matrix(
        (values.ravel().astype("f"), columns.ravel(), np.arange(len(uv) + 1) * 4),
        shape=(len(uv), w * h),
    )


def _fit(actor, samples, fine_tune=False):
    face, bary, light, error, weight = [np.concatenate(col) for col in zip(*samples)]
    points, index = np.unique(actor.v.round(5), axis=0, return_inverse=True)
    index = index.ravel()
    tri = index[actor.faces]
    edges = sparse.csr_matrix(
        (np.ones(tri.size, "f"), (tri.ravel(), tri[:, [1, 2, 0]].ravel())),
        shape=(len(points), len(points)),
    )
    edges += edges.T
    # Preserve material boundaries while denoising underobserved folds.
    tex = np.asarray(actor.pic.resize((512, 512)), dtype="f")
    x, y = (actor.uv * 512).astype("i").clip(0, 511).T
    tint = np.zeros((len(points), 3), "f")
    np.add.at(tint, index, tex[y, x, :3])
    tint /= np.bincount(index)[:, None]
    p, q = edges.nonzero()
    edges.data[:] = (0.8 if fine_tune else 1.4) / (
        1 + np.mean((tint[p] - tint[q]) ** 2, 1) / 32**2
    )
    degree = np.asarray(edges.sum(axis=1))
    mesh = sparse.csr_matrix(
        (bary.ravel(), tri[face].ravel(), np.arange(len(face) + 1) * 3),
        shape=(len(face), len(points)),
    )
    uv = np.einsum("ij,ijk->ik", bary, actor.uv[actor.faces[face]])
    size = tuple(max(1, s // (20 if fine_tune else 32)) for s in actor.pic.size)
    grid = _grid(uv, *size)
    # Alternate updates of the broad response on the body and local UV
    # residuals. Coherent evidence across many observations can overcome the
    # stronger regularizer on the grid. A single glimpse cannot.
    body = np.zeros((len(points), 3), "f")
    atlas = np.zeros((grid.shape[1], 3), "f")
    scales = (0.40, 0.24, 0.135, 0.095) if fine_tune else (0.50, 0.32, 0.22, 0.16)
    for scale in scales:
        fine = grid @ atlas
        residual = error - light * (mesh @ body + fine)
        confidence = weight[:, None] / np.sqrt(1 + (residual / scale) ** 2)
        obs = mesh.T @ (confidence * light * (error - light * fine))
        denom = mesh.T @ (confidence * light**2) + degree + 0.25
        for _ in range(18):
            body = (obs + edges @ body) / denom
        obs = grid.T @ (confidence * light * (error - light * (mesh @ body)))
        atlas = (obs / (grid.T @ (confidence * light**2) + 3)).clip(-0.15, 0.15)
    # Average split vertex corrections before rasterizing back to the full
    # atlas. Otherwise adjacent UV charts could disagree along a visible seam.
    fine = np.zeros_like(body)
    np.add.at(fine, index, _grid(actor.uv, *size) @ atlas)
    gain = body + fine / np.bincount(index)[:, None]
    gain = (gain - 0.12 * gain.mean(1, keepdims=True)).clip(-0.34, 0.44)
    return np.ascontiguousarray(np.log1p(gain[index]), "f")


def diverse_samples(groups, limit=108):
    """Select one well-aligned pose per action per round, skipping duplicates."""
    result = {}
    seen = set()
    for rank in range(max(map(len, groups.values()), default=0)):
        for name, keys in groups.items():
            if rank >= len(keys):
                continue
            key, signature = keys[rank]
            if signature in seen:
                continue
            seen.add(signature)
            result.setdefault(name, []).append(key)
            if len(seen) == limit:
                return result
    return result


def aligned_training(bank, path, exclude=(), limit=108, minimum=0.76):
    """Use prior native-view scores to avoid learning occluders and bad poses."""
    from pose_matches import embedded_frames, signature
    from repair_guards import VIEWER

    actions = _catalog()[bank]["actions"]
    groups = {}
    reserved = set()
    for name in exclude:
        frames = embedded_frames(VIEWER, bank, actions[name]["id"])
        reserved.update(signature(frames, k) for k in range(len(frames[0])))
    with np.load(path) as scores:
        for name in scores.files:
            if name in exclude or name.startswith(
                ("BeingCarried", "BeingLifted", "BeingDropped", "WaitingHidden")
            ):
                continue
            frames = embedded_frames(VIEWER, bank, actions[name]["id"])
            totals = scores[name][1, :, :, :3].sum(axis=1, dtype=float)
            if totals.shape != (len(frames[0]), 3):
                raise ValueError(f"{bank} {name} has inconsistent pose counts")
            overlap = totals[:, 0] / totals.sum(1).clip(1)
            groups[name] = [
                (int(k), signature(frames, k))
                for k in np.argsort(-overlap, kind="stable")
                if overlap[k] >= minimum and signature(frames, k) not in reserved
            ]
    training = diverse_samples(groups, limit=limit)
    for name, keys in _training(actions, limit=48).items():
        if name in exclude:
            continue
        frames = embedded_frames(VIEWER, bank, actions[name]["id"])
        extra = {k for k in keys if signature(frames, k) not in reserved}
        if extra:
            training[name] = sorted(extra.union(training.get(name, ())))
    if not training:
        raise ValueError(f"No training frames for {bank}")
    return training


def prepare(
    bank,
    src,
    dest,
    *,
    lighting=None,
    scores=None,
    exclude=(),
    interior_weighting=False,
    fine_tune=False,
):
    """Write a new GLB with the main body albedo revised in bind space."""
    src, dest = Path(src), Path(dest)
    if src.resolve() == dest.resolve():
        raise ValueError("Use a distinct destination for the texture refinement")
    if lighting is None:
        lighting = json.loads(
            (src.parent.parent / "results" / f"{bank}.light.json").read_bytes()
        )
    if scores is None and exclude:
        raise ValueError("Held-out clips require prior scores")
    if fine_tune and (scores is None or not interior_weighting):
        raise ValueError(
            "Texture fine tuning requires pose scores and interior weighting"
        )
    limit = 326 if fine_tune else (208 if interior_weighting else 108)
    training = (
        _training(_catalog()[bank]["actions"], limit=36)
        if scores is None
        else aligned_training(
            bank, scores, exclude, limit, minimum=0.72 if fine_tune else 0.76
        )
    )
    actor, doc = subset(src, tuple(training))
    ras = Fast(bank, height(bank), 1, style=STYLES[lighting["style"]], model=actor)
    correction = _fit(
        actor,
        _observe(bank, ras, training, lighting, interior_weighting, fine_tune),
        fine_tune,
    )
    if scores is not None:
        correction = (
            (correction * (1.85 if fine_tune else 1.65)).clip(-0.53, 0.525).astype("f")
        )
    _replace(actor, doc, _recolor(actor, correction), dest)
    return dest
