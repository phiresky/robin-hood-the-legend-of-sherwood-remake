"""Refine campaign body albedo under a bank's chosen lighting and resolve.

Run from output/cast with the input GLBs under models/ next to results/.
The registered reference RGB pixels constrain a single correction field in
bind space. Never optimize a camera-specific map or change the animation.
"""

import json
from pathlib import Path

import numpy as np
from carryfit import subset
from fastbake import STYLES, Fast, height
from reconstruct_color import _projector, _recolor, _replace, _sample
from reconstruct_light import grade
from reconstruct_score import _catalog, _reference, _rendered, sample
from scipy import sparse

# Include changes of support, trunk angle and arm occlusion as well as gait.
_FAMILIES = (
    "WalkingUpright",
    "RunningUpright",
    "WaitingUprightBored",
    "WalkingStairs",
    "WalkingSword",
    "Striking",
    "Parrying",
    "Strafing",
    "WaitingSword",
    "WalkingCrouched",
    "Aiming",
    "Shooting",
    "Looking",
    "Extracting",
    "Climbing",
    "Jumping",
    "BeingHit",
    "Provoking",
    "WaitingUpright",
)
_LUMA = np.array([0.2126, 0.7152, 0.0722], "f")


def _training(actions, limit=26):
    """Exclude entire score clips where possible, and always exclude test times."""
    holdout = set(sample(actions))
    excluded = {n for n, _ in holdout}
    times = {
        n: [k for k in range(a["poses"]) if (n, k) not in holdout]
        for n, a in sorted(actions.items())
        if a["directions"] == 16
    }
    available = [n for n, ks in times.items() if ks and n not in excluded]
    names = []
    for family in _FAMILIES:
        options = [n for n in available if n.startswith(family) and n not in names]
        if options:
            names.append(
                family
                if family in options
                else max(options, key=lambda n: len(times[n]))
            )
    if sum(len(times[n]) for n in names) < limit:
        names.extend(n for n, ks in times.items() if ks and n not in names)
    selected = {}
    for _ in range(limit):
        for name in names:
            keys = times[name]
            if not keys:
                continue
            used = selected.setdefault(name, [])
            # Begin near peak motion. Subsequent samples maximize separation.
            k = (
                max(keys, key=lambda i: min(abs(i - j) for j in used))
                if used
                else keys[len(keys) // 2]
            )
            used.append(k)
            keys.remove(k)
            if sum(map(len, selected.values())) == limit:
                return selected
    if not selected:
        raise ValueError("No non-evaluation poses in the action bank")
    return selected


def _pixels(hit, ref, pred, exposure, offset, nfaces):
    y, x = np.nonzero(
        (hit[:, :, 0] > 0) & (hit[:, :, 0] <= nfaces) & (hit[:, :, 3] > 0.24)
    )
    face, u, v, cosine, shine = hit[y, x].T
    mid = hit.shape[0] // 2

    def read(data):
        rgb, mask, left, top = data
        values, w = _sample(rgb, mask, y - mid - top, x - mid - left)
        return values, w, (rgb[mask] @ _LUMA)

    target, a, source_luma = read(ref)
    current, b, model_luma = read(pred)
    if min(len(model_luma), len(source_luma)) < 16:
        return None
    # Invert the additive part of the resolve and the directional highlight.
    # A relative change in base color affects only the diffuse component.
    diffuse = (current - offset - exposure * shine[:, None]).clip(10, 255)
    confidence = a * b * cosine / (1 + shine / 40)
    use = confidence > 0.12
    if not np.any(use):
        return None
    # Preserve the dynamic range of the original. Pixel registration alone
    # tends to flatten material changes where two moving silhouettes differ.
    spread = max(10, model_luma.std())
    z = ((current @ _LUMA - model_luma.mean()) / spread).clip(-2, 2)
    contrast = (source_luma.std() - spread).clip(-22, 22)
    error = target - current + z[:, None] * contrast * 0.8
    return (
        face[use].astype("i") - 1,
        np.stack([1 - u - v, u, v], 1)[use],
        diffuse[use] / 96,
        error[use] / 96,
        confidence[use],
    )


def _observe(bank, ras, training, curve):
    nf = len(ras.m.faces)
    if not np.array_equal(ras.faces[:nf], ras.m.faces):
        raise ValueError(f"{bank}: unexpected body mesh order")
    transform = grade(**curve) if curve else None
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
                obs = _pixels(hits[d], ref, pred, exposure, offset, nf)
                if obs is not None:
                    yield obs


def _fit(actor, samples):
    face, uv, light, error, weight = [np.concatenate(col) for col in zip(*samples)]
    points, index = np.unique(actor.v.round(5), axis=0, return_inverse=True)
    index = index.ravel()
    tri = index[actor.faces]
    count = len(points)
    edges = sparse.csr_matrix(
        (np.ones(tri.size, "f"), (tri.ravel(), tri[:, [1, 2, 0]].ravel())),
        shape=(count, count),
    )
    edges += edges.T
    edges.data.fill(1)
    # Let the residual vary more rapidly across existing material boundaries.
    tex = np.asarray(actor.pic.resize((512, 512)), dtype="f")
    x, y = (actor.uv * 512).astype("i").clip(0, 511).T
    tint = np.zeros((count, 3), "f")
    np.add.at(tint, index, tex[y, x, :3])
    tint /= np.bincount(index)[:, None]
    p, q = edges.nonzero()
    edges.data[:] = 2 / (1 + np.mean((tint[p] - tint[q]) ** 2, 1) / 40**2)
    degree = np.asarray(edges.sum(axis=1))
    # Solve a robust weighted least squares system with a smoothness prior
    # directly on the welded body. Confidence comes from projected area,
    # visibility in both images, and agreement across times and headings.
    splat = sparse.csr_matrix(
        (uv.ravel(), (tri[face].ravel(), np.repeat(np.arange(len(face)), 3))),
        shape=(count, len(face)),
    )
    delta = np.zeros((count, 3), "f")
    for _ in range(3):
        residual = error - light * (splat.T @ delta)
        confidence = weight[:, None] / np.sqrt(1 + (residual / 0.30) ** 2)
        obs = splat @ (confidence * light * error)
        denom = splat @ (confidence * light**2) + degree + 0.4
        for _ in range(24):
            delta = (obs + edges @ delta) / denom
    # A bounded, low frequency update preserves skin and cloth detail.
    gain = (delta - 0.18 * delta.mean(1, keepdims=True)).clip(-0.30, 0.36)
    return np.ascontiguousarray(np.log1p(gain[index]), "f")


def prepare(bank, src, dest, *, lighting=None):
    """Write the GLB with the revised base color and all other streams untouched."""
    src, dest = Path(src), Path(dest)
    if src.resolve() == dest.resolve():
        raise ValueError("Use a distinct destination for the texture refinement")
    if lighting is None:
        lighting = json.loads(
            (src.parent.parent / "results" / f"{bank}.light.json").read_bytes()
        )
    training = _training(_catalog()[bank]["actions"])
    actor, doc = subset(src, tuple(training))
    ras = Fast(bank, height(bank), 1, style=STYLES[lighting["style"]], model=actor)
    correction = _fit(actor, _observe(bank, ras, training, lighting["curve"]))
    _replace(actor, doc, _recolor(actor, correction), dest)
    return dest
