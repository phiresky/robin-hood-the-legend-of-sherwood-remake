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


def crown(v, scale, widen, trim, shift=0):
    # The dome needs more width above the visor. Fade the vertical and
    # horizontal displacements into the neck with zero derivative at the lower boundary.
    depth = (v[:, 1].max() - v[:, 1]) * scale
    t = np.clip(1 - depth / 9, 0, 1)
    w = t * t * (3 - 2 * t)
    dw = 6 * t * (1 - t) * scale / 9
    axis = np.array([-0.15, 0, 0.2]) / scale
    offset = (v - axis) * [widen, 0, 0.4 * widen]
    offset[:, 2] += shift / scale
    t2 = np.clip((11.5 - depth) / 7, 0, 1)
    w2 = t2 * t2 * (3 - 2 * t2)
    dw2 = t2 * (1 - t2) * scale * 6 / 7
    gradient = np.broadcast_to(np.eye(3), (len(v), 3, 3)).copy()
    gradient[:, 0, 0] += w2 * widen
    gradient[:, 2, 2] += w2 * widen * 0.4
    gradient[:, :, 1] += dw2[:, None] * offset
    gradient[:, 1, 1] -= dw * trim / scale
    out = v + w2[:, None] * offset
    out[:, 1] -= w * trim / scale
    return out.astype("f"), gradient


def fit(src, dest):
    if src.resolve() == (dest / src.name).resolve():
        raise ValueError("Use a separate output directory")
    bank = src.stem
    guard = bank.startswith("Guard A")
    if not (guard or bank.startswith("Crossbowman")):
        raise ValueError(bank)
    actions = _catalog()[bank]["actions"]
    test = {a: 1 for a, _ in sample(actions) if a not in CLIPS}
    train = {name: 1 for name in CLIPS if name in actions}
    actor, doc = subset(src, tuple(train) + tuple(test))
    fast = Fast(bank, height(bank), 2, model=actor)
    training = observations(fast, bank, train)
    validation = observations(fast, bank, test)
    scale = fast.zoom / 2

    def assess(param, rows):
        v, _ = crown(actor.v, scale, *param)
        return score(fast, rows, v)[:, :, 0]

    base = (0, 0, 0)
    widths = (0.25, 0.48, 0.70, 0.9) if guard else (0.45, 0.6, 0.75, 0.9)
    trims = (1, 2, 3, 3.4) if guard else (3, 3.4, 3.8)
    shifts = (-0.75, 0, 0.75) if guard else (-0.5, 0, 0.5)
    candidates = [base] + [(a, b, c) for a in widths for b in trims for c in shifts]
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
    doc["asset"].setdefault("extras", {})["spriteReferenceHeight"] = float(
        height(bank) / scale
    )
    store(dest / src.name, actor, doc, v, g)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dest", type=Path)
    a = p.parse_args()
    fit(a.src, a.dest)
