"""Optimize a smooth rest-mesh displacement from multiple complete motion families."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.optimize import minimize

from batches import height
from carryfit import subset
from fastbake import Fast
from pixel_shape import lattice, surface
from reconstruct_score import _catalog, sample
from reconstruct_shape import observations, score, targets
from shape_fit import store
from spatial_pilot import CLIPS
from spatial_splat import Renderer


def optimize(fast, rows, basis, enabled, strength):
    # Solve small GPU batches independently. A robust center across motion
    # groups gives a single bind field without retaining all projected points.
    estimates = []
    scale = fast.zoom / 2
    strain = [basis(i)[::16] / scale for i in range(3)]
    raster = Renderer()
    try:
        for i in range(0, len(rows), 16):
            batch = rows[i : i + 16]
            w, forward, backward = surface(fast, batch, basis)
            images = targets(batch) * np.float32(1.35)
            if images.shape[-1] % 4:
                images = np.pad(images, ((0, 0), (0, 0), (1, 1), (1, 1)))
            controls = np.zeros(enabled.shape, "f")

            def objective(
                x,
                controls=controls,
                forward=forward,
                backward=backward,
                w=w,
                images=images,
                batch=batch,
            ):
                controls[enabled] = x
                val, g = raster(forward(controls), w, images)
                grad = backward(g) / len(batch)
                value = val / len(batch) + 0.25 * (x @ x)
                for operator in strain:
                    dv = operator @ controls
                    value += strength * np.sum(dv**2)
                    grad += 2 * strength * (operator.T @ dv)
                return value, grad[enabled].astype(float) + 0.5 * x

            result = minimize(
                objective,
                np.zeros(enabled.sum()),
                jac=True,
                method="L-BFGS-B",
                bounds=[(-2, 2)] * enabled.sum(),
                options={"maxiter": 16},
            )
            if not np.isfinite(result.fun):
                raise ValueError("Nonfinite mesh fit")
            controls[enabled] = result.x
            estimates.append(controls.copy())
            print(i, len(batch), round(result.fun, 2), flush=True)
    finally:
        raster.close()
    return np.median(estimates, axis=0) / scale


def trial(src, dest, spacing, strength):
    if spacing <= 0 or strength < 0:
        raise ValueError("Invalid lattice settings")
    bank = src.stem
    actions = _catalog()[bank]["actions"]
    test = {a: 1 for a, _ in sample(actions) if a not in CLIPS}
    names = [
        a
        for a, info in actions.items()
        if a not in test
        and a not in CLIPS
        and a != "WaitingHidden"
        and info["directions"] == 16
        and info["poses"]
    ]
    rng = np.random.default_rng(302)
    rng.shuffle(names)
    train = {name: 2 for name in names}
    actor, doc = subset(src, tuple(train) + tuple(test))
    fast = Fast(bank, height(bank), 1, model=actor)
    training = observations(fast, bank, train)
    rng.shuffle(training)
    validation = observations(fast, bank, test)
    enabled, basis = lattice(actor, fast.zoom / 2 * 4.5 / spacing)
    print(
        "poses", len(training), len(validation), "controls", enabled.sum(), flush=True
    )
    c = optimize(fast, training, basis, enabled, strength)
    delta = basis() @ c
    jac = np.stack([basis(i) @ c for i in range(3)], axis=2)

    def normals(v):
        a, b, d = v[actor.faces].transpose(1, 0, 2)
        return np.cross(b - a, d - a)

    old = normals(actor.v)
    before = score(fast, validation, actor.v)[:, :, 0]
    dest.mkdir(parents=True, exist_ok=True)
    stats = []
    for f in (1.0, 0.75, 0.5, 0.25):
        grad = np.eye(3) + f * jac
        det = np.linalg.det(grad)
        v = (actor.v + f * delta).astype("f")
        if (
            det.min() < 0.55
            or det.max() > 1.8
            or (np.sum(old * normals(v), axis=1) < 0).any()
        ):
            continue
        after = score(fast, validation, v)[:, :, 0]
        record = {
            "scale": f,
            "before": before.mean(),
            "after": after.mean(),
            "worst_clip": (after - before).mean(1).min(),
            "max_delta": float(
                np.linalg.norm(v - actor.v, axis=1).max() * fast.zoom / 2
            ),
        }
        print(record, flush=True)
        stats.append(record)
        if record["after"] > record["before"] and record["worst_clip"] > -0.012:
            store(dest / src.name, actor, doc, v, grad)
            break
    (dest / "mesh.json").write_text(
        json.dumps(
            {
                "training_keys": len(training),
                "validation_keys": len(validation),
                "controls": int(enabled.sum()),
                "trials": stats,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dest", type=Path)
    p.add_argument("--spacing", type=float, default=2.2)
    p.add_argument("--strength", type=float, default=1.5)
    a = p.parse_args()
    trial(a.src, a.dest, a.spacing, a.strength)
