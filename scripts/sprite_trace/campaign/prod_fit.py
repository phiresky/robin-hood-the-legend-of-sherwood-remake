"""Measure crossbow limb thickness with fixed nock locations."""

import argparse
import json
from pathlib import Path

import numpy as np

from arsenal import ash
from batches import height
from carryfit import subset
from fastbake import Fast
from reconstruct_shape import observations, score
from repair_cast import save
from stock_fit import ACTIONS


def thicken(vertices, factor):
    # Each capped cylinder has two center vertices and ten pairs along its rim.
    parts = vertices.reshape(-1, 22, 3).copy()
    center = parts[:, [0, 3]].copy()
    if not np.allclose(center[:-1, 1], center[1:, 0], atol=1e-6):
        raise ValueError("Unexpected limb topology")
    rim = parts[:, [1, 2, *range(4, 22)]].reshape(len(parts), 10, 2, 3)
    if not np.allclose(rim.mean(1), center, atol=1e-6):
        raise ValueError("Unexpected rim layout")
    parts[:, [1, 2, *range(4, 22)]] = (
        center[:, None] + factor * (rim - center[:, None])
    ).reshape(-1, 20, 3)
    return parts.reshape(-1, 3)


def trial(src, out):
    bank = src.stem
    train = {name: 3 for name in sorted(ACTIONS)}
    held = {
        name: 3
        for name in ["StandingUpBow", "Rolling", "ClimbingLadderUp", "StandingUpSword"]
    }
    actor, doc = subset(src, tuple(train) + tuple(held))
    fast = Fast(bank, height(bank), 2, model=actor)
    training = observations(fast, bank, train)
    validation = observations(fast, bank, held)
    pr = actor.a.meshes[actor.nodes[actor.names["Crossbow"]].mesh].primitives[0]
    attr = pr.attributes.POSITION
    v = actor.get(attr).copy()
    selected = np.isclose(actor.get(pr.attributes.COLOR_0), ash).all(1)
    if selected.sum() != 396:
        raise ValueError("Expected 18 separate crossbow limb sections")
    body = len(actor.v)
    part = fast.v[body : body + len(v), :3]
    np.testing.assert_allclose(part, v)

    def assess(factor, rows):
        part[selected] = thicken(v[selected], factor)
        return score(fast, rows, actor.v)[:, :, 0]

    scores = {
        f: float(assess(f, training).mean()) for f in (0.85, 1.0, 1.15, 1.3, 1.45, 1.6)
    }
    choice = max(scores, key=scores.get)
    change = assess(choice, validation) - assess(1.0, validation)
    report = {
        "scores": scores,
        "choice": choice,
        "held": float(change.mean()),
        "worst": float(change.mean(1).min()),
    }
    print(report)
    out.mkdir(parents=True, exist_ok=True)
    (out / "limbs.json").write_text(json.dumps(report, indent=2))
    if choice == 1 or change.mean() < 0 or report["worst"] < -0.005:
        return
    v[selected] = thicken(v[selected], choice)
    acc = doc["accessors"][attr]
    view = doc["bufferViews"][acc["bufferView"]]
    if (
        v.dtype != np.float32
        or view.get("byteStride", 12) != 12
        or v.nbytes + acc.get("byteOffset", 0) > view["byteLength"]
    ):
        raise ValueError("Unexpected vertex encoding")
    start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    binary = bytearray(actor.data)
    binary[start : start + v.nbytes] = v.tobytes()
    acc.update(min=v.min(0).tolist(), max=v.max(0).tolist())
    save(out / src.name, doc, binary)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    a = p.parse_args()
    trial(a.src, a.out)
