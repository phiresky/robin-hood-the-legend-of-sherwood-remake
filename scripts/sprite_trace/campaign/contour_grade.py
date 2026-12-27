"""Fit an action-independent edge color correction on native pixels.

Run from output/cast. Estimate separate matte, direction and local contrast
terms from locomotion. Hold out entire actions for acceptance.
"""

import argparse
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np

from edge_study import extract, light
from pixel_light import palette
from reconstruct_pixels import reader
from reconstruct_score import _reference


def samples(rgb, mask):
    """Four-connected coverage, directional exposure and inward gradients."""
    padded = np.pad(mask, 1)
    rim = mask & ~(
        padded[2:, 1:-1] & padded[:-2, 1:-1] & padded[1:-1, 2:] & padded[1:-1, :-2]
    )
    y, x = np.nonzero(rim)
    yy = y[:, None] + np.array([-1, 1, 0, 0])
    xx = x[:, None] + np.array([0, 0, -1, 1])
    valid = padded[yy + 1, xx + 1].astype("f")
    n = valid.sum(1)
    color = rgb[y, x].astype("f")
    adjacent = rgb[yy.clip(0, mask.shape[0] - 1), xx.clip(0, mask.shape[1] - 1)]
    gradient = ((adjacent - color[:, None]) * valid[:, :, None]).sum(1) / n.clip(1)[
        :, None
    ]
    return (
        y,
        x,
        np.column_stack(
            (color, gradient, n, valid[:, 1] - valid[:, 0], valid[:, 3] - valid[:, 2])
        ),
    )


def design(data):
    color = data[:, :3]
    return np.stack(
        (
            np.full_like(color, 80),
            color - 80,
            data[:, 3:6],
            *[
                np.broadcast_to(z[:, None] * 64, color.shape)
                for z in (data[:, 6] - 2, data[:, 7], data[:, 8])
            ],
        ),
        axis=2,
    )


def solve(data, ref):
    # Regularized robust regression reduces the influence of shifted limbs.
    result = []
    for a, d in zip(
        design(data).transpose(1, 0, 2), (ref - data[:, :3]).T, strict=True
    ):
        w = np.ones(len(d))
        for _ in range(5):
            mat = a.T * w
            coeff = np.linalg.solve(mat @ a + np.eye(6) * len(d) * 90, mat @ d)
            w = 12 / np.maximum(np.abs(d - a @ coeff), 12)
        result.append(coeff)
    return np.array(result)


def predict(data, coeff):
    correction = np.einsum("ijk,jk->ij", design(data), coeff)
    rgb = palette(data[:, :3] + correction.clip(-48, 48))
    rgb[:, 0] = rgb[:, 0].clip(8)
    return rgb


def apply(rgb, mask, coeff):
    out = rgb.copy()
    y, x, data = samples(rgb, mask)
    out[y, x] = predict(data, coeff)
    return out


def evaluate(data, ref, coeff):
    rgb = data[:, :3] if coeff is None else predict(data, coeff)
    delta = rgb.astype("f") - ref
    return {
        "mae": float(np.abs(delta).mean()),
        "contrast": float(abs((rgb @ light).std() - (ref @ light).std())),
        "bias": float(abs((delta @ light).mean())),
        "pixels": len(ref),
    }


def fit(bank, prior):
    groups = [[], []]
    actions = [set(), set()]
    with ZipFile(prior / "incremental" / (bank + ".zip")) as archive:
        rows, get = reader(archive)
        names = sorted(
            {
                r["action"]
                for r in rows
                if r["direction"] == 0 and r["action"] != "WaitingHidden"
            }
        )
        locomotion = [
            n for n in names if n.startswith(("Walking", "Waiting", "Running"))
        ]
        train = set(locomotion[:12] or names[: len(names) // 2])
        remaining = [n for n in names if n not in train]
        test = set(remaining[:: max(1, len(remaining) // 20)][:24])
        for r in rows:
            d = r["direction"]
            name = r["action"]
            if d >= 16 or name not in train | test or not r["frames"]:
                continue
            i = int(name in test)
            actions[i].add(name)
            k = len(r["frames"]) // 2
            u, v, _, model = get(r, r["frames"][k])
            rgb, mask = extract(model)
            ref, fg, a, b = _reference(bank, r["action_id"], d, k)
            y, x, data = samples(rgb, mask)
            y += int(v - b)
            x += int(u - a)
            valid = (x >= 0) & (y >= 0) & (y < fg.shape[0]) & (x < fg.shape[1])
            valid[valid] = fg[y[valid], x[valid]]
            groups[i].append((data[valid], ref[y[valid], x[valid]]))
    if any(sum(len(a) for a, b in g) < 500 for g in groups):
        return {"coeff": None, "reason": "insufficient independent samples"}
    (x, y), (a, b) = [list(map(np.concatenate, zip(*g, strict=True))) for g in groups]
    coeff = solve(x, y)
    base = evaluate(x, y, None)

    def score(c):
        m = evaluate(x, y, c)
        return (
            m["mae"] + 0.25 * max(0, m["contrast"] - base["contrast"]) + 0.1 * m["bias"]
        )

    candidates = []
    for slope in (0, 0.15, 0.35):
        c = coeff.copy()
        c[:, 1] = slope
        c[:, 2] = np.minimum(c[:, 2], slope * 0.5)
        for strength in (0.5, 0.75, 1):
            candidate = c * strength
            m = evaluate(x, y, candidate)
            if m["contrast"] <= base["contrast"] + 1.25:
                candidates.append(candidate)
    chosen = min(candidates or [coeff * 0.1], key=score)
    before = evaluate(a, b, None)
    after = evaluate(a, b, chosen)
    accept = (
        after["mae"] < before["mae"]
        and after["contrast"] <= before["contrast"] + 2
        and after["bias"] <= before["bias"] + 2
    )
    return {
        "coeff": chosen.tolist() if accept else None,
        "before": before,
        "trial": after,
        "train": sorted(actions[0]),
        "test": sorted(actions[1]),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("prior", type=Path)
    p.add_argument("dest", type=Path)
    p.add_argument("banks", nargs="+")
    args = p.parse_args()
    args.dest.mkdir(exist_ok=True, parents=True)
    for bank in args.banks:
        result = fit(bank, args.prior)
        (args.dest / (bank + ".json")).write_text(json.dumps(result, indent=2))
        print(
            bank,
            result.get("before"),
            result.get("trial"),
            result["coeff"] is not None,
            flush=True,
        )
