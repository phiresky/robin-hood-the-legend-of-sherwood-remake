"""Fit one renderer profile per bank. All clips and views share the same light."""

from pathlib import Path

import numpy as np
from batches import height
from carryfit import subset
from fastbake import STYLES, Fast
from pixel_shadow import _shadow
from reconstruct_score import _catalog, _place, _reference, _rendered, sample


def _measure(raster, poses, profile, transform):
    # Pool counts instead of rewarding near-empty, mostly occluded shadows.
    shared = body = error = hit = area = 0
    src = []
    dst = []
    for matrix, refs in poses:
        frames = raster.render(matrix, shadow=profile)
        for ref, frame in zip(refs, frames, strict=True):
            render = _rendered(transform(frame) if transform else frame)
            (a, sa), (b, sb) = _place((ref, render))
            same = a & b
            target, current = _shadow(ref[0]), _shadow(render[0])
            a[sa] = target
            b[sb] = current
            count = np.count_nonzero(a & b)
            hit += count
            area += np.count_nonzero(target) + np.count_nonzero(current) - count
            x = ref[0][same[sa]]
            y = render[0][same[sb]]
            src.append(x)
            dst.append(y)
            shared += len(x)
            body += np.count_nonzero(ref[1]) + np.count_nonzero(render[1]) - len(x)
            error += np.abs(x.astype("i2") - y).sum()
    if not shared:
        return 0.0, 0.0, 255.0, 255.0
    contrast = abs(np.concatenate(src).std() - np.concatenate(dst).std())
    return hit / max(area, 1), shared / body, error / (3 * shared), contrast


def _poses(bank, raster, actions, keys):
    result = []
    for name, k in keys:
        refs = [_reference(bank, actions[name]["id"], d, k) for d in range(16)]
        matrix = list(raster.matrices(name, k + 1))[-1]
        result.append((matrix, refs))
    return result


def _accept(base, candidate):
    old_shadow, old_overlap, old_mae, old_contrast = base
    shadow, overlap, mae, contrast = candidate
    return (
        shadow >= old_shadow
        and overlap >= old_overlap
        and mae <= old_mae
        and contrast <= old_contrast + 2.5
    )


def fit(bank, model: Path, params: dict, previous=None, transform=None):
    """Fit on 16 headings per pose. Check the selected profile on unseen keys.

    Parameters after the legacy three are horizontal and vertical shadow
    expansion, vertical offset in native pixels, key/fill balance, edge
    brightening and minimum covered subsamples per foreground pixel.
    """
    actions = _catalog()[bank]["actions"]
    keys = [
        (name, row["poses"] // 3)
        for name, row in actions.items()
        if name.startswith(("Walking", "Running", "Waiting"))
        and row["directions"] == 16
        and row["poses"] > 0
        and name != "WaitingHidden"
    ]
    keys.sort(key=lambda pair: (-pair[1], pair[0]))
    check = sample(actions)
    train = keys[:3] + check[::6]
    valid = check[1::2]
    actor, _ = subset(model, tuple(name for name, _ in train + valid))
    raster = Fast(bank, height(bank), 1, model=actor, style=STYLES[params["style"]])
    poses = _poses(bank, raster, actions, train)
    held = _poses(bank, raster, actions, valid)
    start = tuple(previous or (0, 0.065, 3 if raster.gain is not None else 0))
    if len(start) == 3:
        start += (0, 0, 0, 0, 0, 2)
    baseline = _measure(raster, poses, start, transform)
    best = start
    score = baseline

    # Optimize the ground plane first. Test horizontal and vertical scale
    # jointly so a long mounted silhouette can widen without growing deeper.
    for changes in (
        [{3: x, 4: y} for x in (-0.08, 0, 0.09, 0.17) for y in (-0.12, 0, 0.14)],
        [{5: y} for y in (-1.25, -0.5, 0.5, 1.25)],
        [{1: z} for z in (0.0, 0.04, 0.085, 0.13)],
        [{0: x} for x in (-0.018, 0, 0.018)],
        [{2: i} for i in range(4)],
    ):
        origin = best
        for change in changes:
            trial = tuple(change.get(i, v) for i, v in enumerate(origin))
            if trial != origin:
                value = _measure(raster, poses, trial, transform)
                if value[0] > score[0]:
                    best, score = trial, value

    # Exclude profiles that flatten contrast or gain color accuracy by
    # erasing silhouette pixels. Keep the shadow-only option as a fallback.
    shadow_only = best
    for changes in (
        [{6: f} for f in (-0.12, 0.12, 0.25, 0.4)],
        [{7: e} for e in (-0.8, -0.4, 0.4, 0.8)],
        [{8: 1}, {8: 3}],
    ):
        origin = best
        for change in changes:
            trial = tuple(change.get(i, v) for i, v in enumerate(origin))
            value = _measure(raster, poses, trial, transform)
            if (
                _accept(baseline, value)
                and value[2] + 0.12 * value[3] < score[2] + 0.12 * score[3]
            ):
                best, score = trial, value

    original = _measure(raster, held, start, transform)
    for candidate in dict.fromkeys((best, shadow_only, start[:6] + best[6:])):
        if candidate == start:
            continue
        result = _measure(raster, held, candidate, transform)
        if _accept(original, result):
            return candidate
    return previous
