"""Refine a bind-space field across motion families with a strain penalty.

The input is a fitted rig. Optimize residual shape using different support
radii and a different set of pose samples from the coarse lattice fit.
"""

import shutil
import time
from pathlib import Path

import numpy as np
from carryfit import subset
from fastbake import Fast, height
from pixel_shape import lattice, surface
from reconstruct_score import _catalog
from reconstruct_score import sample as holdout
from reconstruct_shape import observations, score, targets
from scipy.optimize import minimize
from sequence_fit import silhouette_loss
from shape_fit import store


def training_plan(actions, skip):
    plan = {}
    for family, count in (
        ("WalkingUpright", 2),
        ("RunningUpright", 2),
        ("WalkingStairs", 2),
        ("WalkingBackwards", 2),
        ("WaitingUpright", 1),
        ("WaitingSword", 1),
        ("WalkingCrouched", 1),
        ("WalkingSword", 1),
        ("StrafingRight", 2),
        ("StrikingStraight", 1),
        ("StrikingRight", 1),
        ("StrikingLeft", 1),
        ("WalkingAlerted", 1),
        ("Shooting", 1),
        ("Jumping", 1),
        ("Climbing", 1),
        ("Hitting", 1),
        ("Parrying", 1),
    ):
        choices = [
            name
            for name in actions
            if name.startswith(family)
            and name not in skip
            and actions[name]["directions"] == 16
            and actions[name]["poses"] > 0
        ]
        if choices:
            plan[min(choices, key=lambda a: (len(a), a))] = count
    return plan


def solve(fast, rows, enabled, basis, mounted):
    weights, forward, backward = surface(fast, rows, basis)
    # Each horse and rider shares a single field. The mesh contains more
    # large, smooth surfaces than a human rig and gets stronger regularization.
    rigidity = 0.55 if mounted else 0.4
    target = targets(rows) * np.float32(1.23 if mounted else 1.4)
    ctrl = np.zeros(enabled.shape, "f")
    # Penalize spatial derivatives rather than large coherent displacements.
    # Sample the Jacobian on the actual mesh, including sewn UV boundaries.
    scale = fast.zoom * 0.5
    strain = [basis(i)[::16] / scale for i in range(3)]

    def objective(x):
        ctrl[enabled] = x
        loss, g = silhouette_loss(forward(ctrl), weights, target)
        value = loss / len(rows) + 0.12 * (x @ x)
        grad = backward(g) / len(rows)
        for operator in strain:
            d = operator @ ctrl
            value += rigidity * np.sum(d * d)
            grad += 2 * rigidity * (operator.T @ d)
        return value, grad[enabled].astype(float) + 0.24 * x

    result = minimize(
        objective,
        np.zeros(enabled.sum()),
        jac=True,
        method="L-BFGS-B",
        bounds=[(-1.25, 1.25)] * enabled.sum(),
        options={"maxiter": 10, "ftol": 1e-7},
    )
    if not np.isfinite(result.fun):
        raise ValueError("Nonfinite residual geometry fit")
    ctrl[enabled] = result.x
    return ctrl


def prepare(bank, src, dest):
    """Retain a single deformation only if it generalizes to held-out actions."""
    start = time.monotonic()
    src, dest = Path(src), Path(dest)
    if src.resolve() == dest.resolve() or (dest.exists() and src.samefile(dest)):
        raise ValueError("Use a separate output GLB")
    dest.parent.mkdir(parents=True, exist_ok=True)
    actions = _catalog()[bank]["actions"]
    skip = {a for a, _ in holdout(actions)}
    train = training_plan(actions, skip)
    check = {name: 1 for name in sorted(skip)}
    if len(train) < 3 or not check:
        shutil.copyfile(src, dest)
        return {"bank": bank, "accepted": False, "reason": "Too few motions"}
    actor, doc = subset(src, tuple(train) + tuple(check))
    fast = Fast(bank, height(bank), 1, model=actor)
    training = observations(fast, bank, train)
    validation = observations(fast, bank, check)
    scale = fast.zoom * 0.5
    mounted = bank.startswith("Knight")
    step = 3.8 if mounted else 2.45
    # lattice() uses a 4.5-pixel basis. Adjust its sampling pitch while
    # keeping projection, Jacobians and displacement units at native scale.
    enabled, basis = lattice(actor, scale * 4.5 / step)
    if not enabled.any() or not training or not validation:
        shutil.copyfile(src, dest)
        return {"bank": bank, "accepted": False, "reason": "No usable field"}
    c = solve(fast, training, enabled, basis, mounted) / scale
    delta = basis() @ c
    tangent = np.stack([basis(i) @ c for i in range(3)], axis=2)

    def normals(v):
        a, b, d = v[actor.faces].transpose(1, 0, 2)
        return np.cross(b - a, d - a)

    old = normals(actor.v)
    for factor in (1.0, 0.8, 0.6, 0.4, 0.2):
        grad = np.eye(3) + factor * tangent
        revised = (actor.v + factor * delta).astype("f")
        det = np.linalg.det(grad)
        safe = (
            det.min() > 0.56
            and det.max() < 1.8
            and np.all(np.sum(old * normals(revised), axis=1) >= 0)
        )
        if safe:
            break
    before = score(fast, validation, actor.v)
    after = score(fast, validation, revised)
    change = after - before
    accepted = bool(
        safe
        and change[:, :, 0].mean() > 0.0005
        and change[:, :, 0].mean(1).min() > -0.015
    )
    if accepted:
        store(dest, actor, doc, revised, grad)
    else:
        shutil.copyfile(src, dest)
    return {
        "bank": bank,
        "safe": bool(safe),
        "accepted": accepted,
        "seconds": round(time.monotonic() - start, 2),
        "training": 16 * len(training),
        "validation": 16 * len(validation),
        "before": before.mean((0, 1)).tolist(),
        "after": after.mean((0, 1)).tolist(),
        "minimum": float(change[:, :, 0].mean(1).min()),
        "factor": factor,
        "max_px": float(factor * scale * np.linalg.norm(delta, axis=1).max()),
        "det": float(det.min()),
    }
