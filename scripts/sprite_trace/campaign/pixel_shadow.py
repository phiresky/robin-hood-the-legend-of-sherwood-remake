"""Fit one ground light per bank from the original sprite shadow keys.

Run from output/cast. All poses share a projection to avoid shimmer between
frames. Foreground-only grading leaves both sprite keys unchanged.
"""

from pathlib import Path

import numpy as np
from batches import height
from carryfit import subset
from fastbake import STYLES, Fast
from fidelity import overlap
from reconstruct_score import _catalog, _reference, _rendered


def _shadow(rgb):
    r, g, b = rgb.transpose(2, 0, 1)
    return (r == 0) & (g == 0) & (b == 255)


def _score(raster, poses, dx, dz):
    # Score the four dilations on the same rasterization. A single pixel
    # border allows the expanded key to extend beyond the current crop.
    common = np.zeros(4)
    union = np.zeros(4)
    for matrix, refs in poses:
        frames = raster.render(matrix, shadow=(dx, dz, 0))
        for (ref, x0, y0), frame in zip(refs, frames, strict=True):
            rgb, body, x, y = _rendered(frame)
            key = np.pad(_shadow(rgb), 1)
            clear = ~np.pad(body, 1)
            horizontal = key.copy()
            horizontal[:, 1:] |= key[:, :-1]
            horizontal[:, :-1] |= key[:, 1:]
            vertical = key.copy()
            vertical[1:] |= key[:-1]
            vertical[:-1] |= key[1:]
            count = np.count_nonzero(ref)
            for i, mask in enumerate(
                (key, horizontal, vertical, horizontal | vertical)
            ):
                mask &= clear
                hit = overlap(ref, mask, x - 1 - x0, y - 1 - y0)
                common[i] += hit
                union[i] += count + np.count_nonzero(mask) - hit
    return common / np.maximum(union, 1)


def fit(bank, model: Path, params: dict):
    """Return optional Fast.render shadow parameters, using all 16 views."""
    actions = _catalog()[bank]["actions"]
    names = [
        name
        for name in (
            "WalkingUpright",
            "RunningUpright",
            "WaitingUpright",
            "WalkingSword",
            "WaitingSword",
        )
        if name in actions
        and actions[name]["directions"] == 16
        and actions[name]["poses"]
    ][:3]
    if not names:
        return None
    actor, _ = subset(model, tuple(names))
    raster = Fast(bank, height(bank), 1, model=actor, style=STYLES[params["style"]])
    poses = []
    for name in names:
        k = actions[name]["poses"] // 4
        refs = []
        for d in range(16):
            rgb, _, x, y = _reference(bank, actions[name]["id"], d, k)
            refs.append((_shadow(rgb), x, y))
        if any(mask.any() for mask, _, _ in refs):
            poses.append((list(raster.matrices(name, k + 1))[-1], refs))
    if not poses:
        return None
    default = 3 if raster.gain is not None else 0
    base = _score(raster, poses, 0, 0.065)
    results = {(0, 0.065): base}
    for dz in (0.025, 0.105):
        results[0, dz] = _score(raster, poses, 0, dz)
    _, depth = max(results, key=lambda key: results[key].max())
    for dx in (-0.025, 0.025):
        results[dx, depth] = _score(raster, poses, dx, depth)
    best = max(results, key=lambda key: results[key].max())
    scores = results[best]
    # Keep the existing renderer for marginal changes in the fitting poses.
    if scores.max() < base[default] + 0.01:
        return None
    return (*best, int(scores.argmax()))
