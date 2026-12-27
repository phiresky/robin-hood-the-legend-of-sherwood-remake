"""Learn a bounded, pose-independent resolve from the training actions."""

import numpy as np
from scipy.ndimage import distance_transform_edt, uniform_filter

from pixel_light import palette

TRAIN = {"WalkingUpright", "WaitingUpright", "WalkingAlerted", "RunningUpright"}


def features(rgb, mask):
    # Neighborhoods use solid samples only. Keyed green and shadow blue
    # would otherwise bias the small weapons and one-pixel silhouette.
    m = mask.astype("f")
    d = distance_transform_edt(np.pad(mask, 1))[1:-1, 1:-1][mask]
    gray = rgb.astype("f") @ np.array([0.213, 0.715, 0.072], "f")
    center = rgb[mask].astype("f")
    y = gray[mask]

    def blur(size):
        return (
            uniform_filter(m * gray, size, mode="constant")[mask]
            / uniform_filter(m, size, mode="constant")[mask]
        )

    light = blur(5)
    tone = (y - 100) / 80
    edge = (d <= 1).astype("f")
    return np.column_stack(
        (
            np.ones(len(y)),
            (center - 100) / 80,
            edge,
            np.minimum(d, 6) / 6,
            (y - blur(3)) / 80,
            (y - light) / 80,
            edge * tone,
            tone * tone,
            np.maximum(0, (y[:, None] - np.arange(30, 231, 40)) / 60),
        )
    )


def learn(x, src, dst):
    c = np.zeros((x.shape[1], 3))
    for _ in range(5):
        e = dst - src - x @ c
        w = 1 / np.maximum(np.abs(e).mean(1), 15)
        a = x.T * w
        c = np.linalg.solve(
            a @ x + np.eye(x.shape[1]) * len(src) * 0.0001, a @ (dst - src)
        )
    return c


def fit(rows):
    x, src, dst = [np.concatenate(col) for col in zip(*rows, strict=True)]
    c = learn(x, src, dst)
    # Reject solutions which simply flatten local contrast to hide registration error.
    best = (np.abs(src - dst).mean(), None)
    base = np.abs(src.std(0) - dst.std(0)).mean()
    for scale in (0.2, 0.4, 0.6, 0.8, 1.0):
        for sharp, slope in [
            (a, b) for a in (0, 20, 40) for b in (0, 8, 16, 24, 32, 48, 64)
        ]:
            coeff = c * scale
            coeff[6] += sharp
            coeff[1:4] += np.eye(3) * slope
            pred = resolve(src, x, coeff)
            err = np.abs(pred - dst).mean()
            if err < best[0] and np.abs(pred.std(0) - dst.std(0)).mean() <= base + 1:
                best = (err, coeff)
    return best[1]


def resolve(src, x, coeff):
    if coeff is None:
        return src
    adjusted = palette(src + np.clip(x @ coeff, -32, 32))
    adjusted[:, 0] = adjusted[:, 0].clip(8)
    return adjusted
