"""Fit a stable per-character resolve from common motion, excluding test clips."""

from itertools import islice

import numpy as np
from batches import height
from carryfit import subset
from fastbake import STYLES, Fast
from reconstruct_score import _reference, _rendered


def grade(exposure, offset):
    """Apply one curve for all views and frames. Preserve both engine keys."""
    ramp = exposure * np.arange(256)[:, None] + np.array(offset)
    lut = np.rint(ramp).clip(0, 255).astype("u1")
    lut[:, 0] = lut[:, 0].clip(1)
    channels = np.arange(3)

    def apply(frame):
        rgb, foreground, x, y = _rendered(frame)
        out = rgb.copy()
        out[foreground] = lut[rgb[foreground], channels]
        return out.tobytes(), rgb.shape[1], rgb.shape[0], x, y

    return apply


def fit(bank, model, actions, style):
    # Pool all headings before computing statistics, so the light continues
    # to move across the surface as the character turns.
    names = []
    for prefix in ("Waiting", "Walking", "Running"):
        candidates = [
            a
            for a, meta in actions.items()
            if a.startswith(prefix) and meta["directions"] == 16 and meta["poses"]
        ]
        if candidates:
            names.append(min(candidates, key=len))
    if not names:
        return None
    actor, _ = subset(model, tuple(names))
    raster = Fast(bank, height(bank), 1, style=STYLES[style], model=actor)
    stats = []
    for name in names:
        n = actions[name]["poses"]
        matrices = raster.matrices(name, n)
        for k, matrix in enumerate(islice(matrices, n)):
            if k not in {0, n // 2}:
                continue
            for d, frame in enumerate(raster.render(matrix)):
                ref = _reference(bank, actions[name]["id"], d, k)
                pair = [
                    rgb[mask].astype("f") for rgb, mask, *_ in (ref, _rendered(frame))
                ]
                if min(map(len, pair)) < 32:
                    continue
                stats.append(
                    [[*a.mean(0), (a @ [0.2126, 0.7152, 0.0722]).std()] for a in pair]
                )
    if len(stats) < 16:
        return None
    target, actual = np.median(stats, axis=0)
    exposure = float(np.clip(target[3] / max(1, actual[3]), 0.86, 1.14))
    # Limit chromatic correction to avoid tinting metallic highlights.
    shift = target[:3] - actual[:3]
    shift = shift.mean() + np.clip(shift - shift.mean(), -6, 6)
    offset = np.clip(shift, -14, 14) + (1 - exposure) * actual[:3]
    return {"exposure": exposure, "offset": offset.tolist()}
