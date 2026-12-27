"""Estimate a bounded, pose-independent resolve from aligned color pairs."""

import json
from pathlib import Path

import numpy as np
from batches import height
from carryfit import subset
from fastbake import STYLES, Fast
from reconstruct_light import grade
from reconstruct_score import _place, _reference, _rendered, sample
from scipy.ndimage import gaussian_filter1d

LEVELS = np.array([31, 63, 31])


def palette(rgb):
    # Native decoded samples expand 5 or 6 bits by repeating the high bits.
    code = np.rint(np.clip(rgb, 0, 255) * LEVELS / 255).astype(int)
    shift = np.array([3, 2, 3])
    return ((code << shift) | (code >> (8 - 2 * shift))).astype("u1")


def fit_curve(pairs):
    ref, model = map(np.concatenate, zip(*pairs, strict=True))
    ramp = np.arange(256)
    delta = []
    for a, b in zip(ref.T, model.T, strict=True):
        counts = np.bincount(b.astype(int) * 256 + a, minlength=65536).reshape(256, 256)
        hist = gaussian_filter1d(counts.astype(float), 9, axis=0).cumsum(1)
        median = (hist >= hist[:, -1:] * 0.5).argmax(1)
        diff = (median - ramp) * hist[:, -1] / (hist[:, -1] + 50)
        delta.append(gaussian_filter1d(np.clip(diff, -60, 60), 6))
    return np.array(delta).T


def table(params, delta, strength):
    rgb = np.broadcast_to(np.arange(256)[:, None], (256, 3)).copy()
    if params["curve"]:
        c = params["curve"]
        rgb = np.rint(rgb * c["exposure"] + c["offset"]).clip(0, 255).astype(int)
    rgb[:, 0] = rgb[:, 0].clip(1)
    if strength is None:
        return rgb.astype("u1")
    adjusted = palette(np.arange(256)[:, None] + strength * delta)
    # Reserve red zero, even where an opaque black sample maps to 0.
    adjusted[:, 0] = adjusted[:, 0].clip(8)
    return adjusted[rgb, np.arange(3)]


def resolve(lut):
    def apply(frame):
        img, mask, x, y = _rendered(frame)
        out = img.copy()
        out[mask] = lut[img[mask], np.arange(3)]
        return out.tobytes(), img.shape[1], img.shape[0], x, y

    return apply


def pairs(bank, model, actions, params):
    names = [
        n
        for n in actions
        if n.startswith(("Waiting", "Walking", "Running"))
        and actions[n]["directions"] == 16
    ]
    names = sorted(names, key=lambda n: (-actions[n]["poses"], n))[:7]
    check = sample(actions)
    actor, _ = subset(model, tuple(names + [a for a, _ in check]))
    raster = Fast(bank, height(bank), 1, model=actor, style=STYLES[params["style"]])
    apply = grade(**params["curve"]) if params["curve"] else lambda f: f
    buckets = [[], []]
    for j, keys in enumerate(([(n, actions[n]["poses"] // 2) for n in names], check)):
        for name, k in keys:
            matrix = list(raster.matrices(name, k + 1))[-1]
            for d, frame in enumerate(raster.render(matrix)):
                ref = _reference(bank, actions[name]["id"], d, k)
                cur = _rendered(apply(frame))
                (a, sa), (b, sb) = _place((ref, cur))
                same = a & b
                if same.sum() >= 32:
                    buckets[j].append((ref[0][same[sa]], cur[0][same[sb]]))
    return buckets


def fit(bank, model, actions, params):
    train, test = pairs(bank, model, actions, params)
    delta = fit_curve(train) if train else np.zeros((256, 3))
    a, b = map(np.concatenate, zip(*test, strict=True))
    a = a.astype("i2")
    scores = []
    best = None
    for s in (None, 0, 0.1, 0.2, 0.3):
        value = b if s is None else table({"curve": None}, delta, s)[b, np.arange(3)]
        error = np.abs(a - value).mean()
        spread = abs(a.std() - value.std())
        exact = ((a >> [3, 2, 3]) == (value >> [3, 2, 3])).all(1).mean()
        scores.append([s, float(error), float(spread), float(exact)])
        if s is None or (
            error <= scores[0][1] + 0.05
            and spread <= scores[0][2] + 5
            and exact >= scores[0][3] * 0.95
        ):
            score = error + 0.13 * spread - 20 * exact
            if best is None or score < best[0]:
                best = score, s
    return {
        "strength": best[1],
        "scores": scores,
        "lut": table(params, delta, best[1]).tolist(),
    }


if __name__ == "__main__":
    import sys

    p = Path("../recast")
    roster = json.loads((p / "roster.json").read_bytes())
    for name in sys.argv[1:]:
        data = fit(
            name,
            p / "models" / (name + ".glb"),
            roster[name]["actions"],
            json.loads((p / "results" / (name + ".light.json")).read_bytes()),
        )
        print(
            name,
            data["strength"],
            np.round(np.array([s[1:] for s in data["scores"]]), 3).tolist(),
            flush=True,
        )
