"""Calibrate the crown profile separately under native sprite height normalization."""

import argparse
import json
from pathlib import Path

import numpy as np

from batches import height
from carryfit import subset
from fastbake import Fast
from reconstruct_score import _catalog, sample
from reconstruct_shape import observations, score
from shape_fit import store
from spatial_pilot import CLIPS


def crown(v, scale, widen, trim):
    # The upper nine native pixels correspond to the fitted mail and helmet.
    # Fade into the neck with zero derivative at the lower boundary.
    depth = (v[:, 1].max() - v[:, 1]) * scale
    t = np.clip(1 - depth / 9, 0, 1)
    w = t * t * (3 - 2 * t)
    dw = 6 * t * (1 - t) * scale / 9
    axis = np.array([-0.15, 0, 0.2]) / scale
    offset = (v - axis) * [widen, 0, 0.5 * widen]
    offset[:, 1] = -trim / scale
    gradient = np.broadcast_to(np.eye(3), (len(v), 3, 3)).copy()
    gradient[:, 0, 0] += w * widen
    gradient[:, 2, 2] += w * widen * 0.5
    gradient[:, :, 1] += dw[:, None] * offset
    return (v + w[:, None] * offset).astype("f"), gradient


def fit(src, dest):
    bank = src.stem
    if not bank.startswith("Crossbowman"):
        raise ValueError(bank)
    actions = _catalog()[bank]["actions"]
    test = {a: 1 for a, _ in sample(actions) if a not in CLIPS}
    train = {name: 1 for name in CLIPS}
    actor, doc = subset(src, tuple(train) + tuple(test))
    fast = Fast(bank, height(bank), 2, model=actor)
    training = observations(fast, bank, train)
    validation = observations(fast, bank, test)
    scale = fast.zoom / 2

    def assess(param, rows):
        v, _ = crown(actor.v, scale, *param)
        fast.zoom = 2 * height(bank) / np.ptp(v[:, 1])
        return score(fast, rows, v)[:, :, 0]

    base = (0, 0)
    candidates = [(a, b) for a in (0, 0.15, 0.3, 0.45) for b in (0, 0.5, 1.0, 1.5)]
    values = {pair: assess(pair, training).mean() for pair in candidates}
    selected = max(values, key=values.get)
    before = assess(base, validation)
    after = assess(selected, validation)
    result = {
        "trials": [[*key, val] for key, val in values.items()],
        "selected": selected,
        "before": before.mean(),
        "after": after.mean(),
        "worst": (after - before).mean(1).min(),
    }
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "crown.json").write_text(json.dumps(result, indent=2))
    print(result, flush=True)
    if after.mean() <= before.mean() or result["worst"] < -0.01:
        return
    v, g = crown(actor.v, scale, *selected)

    def normals(p):
        a, b, c = p[actor.faces].transpose(1, 0, 2)
        return np.cross(b - a, c - a)

    if (
        np.min(np.linalg.det(g)) < 0.5
        or (np.sum(normals(actor.v) * normals(v), 1) < 0).any()
    ):
        raise ValueError("Unsafe crown deformation")
    store(dest / src.name, actor, doc, v, g)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dest", type=Path)
    a = p.parse_args()
    fit(a.src, a.dest)
