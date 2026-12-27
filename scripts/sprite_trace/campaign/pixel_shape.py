"""Refine a single smooth, pose-independent lattice on multi-view motion masks."""

import shutil
import time
from pathlib import Path

import numpy as np
from carryfit import subset
from fastbake import Fast, height
from reconstruct_score import _catalog
from reconstruct_score import sample as holdout
from reconstruct_shape import observations, score, targets
from scipy.optimize import minimize
from scipy.sparse import csr_matrix
from sequence_fit import sample, silhouette_loss
from shape_fit import store


def lattice(actor, scale):
    """Quadratic B-splines with analytic derivatives and fixed grip support."""
    step = 4.5 / scale
    p = (actor.v.astype(float) - actor.v.min(0)) / step
    center = np.rint(p).astype("i")
    shape = center.max(0) + 3
    t = p - center
    w = np.stack((0.5 * (0.5 - t) ** 2, 0.75 - t * t, 0.5 * (0.5 + t) ** 2), axis=2)
    dw = np.stack((t - 0.5, -2 * t, t + 0.5), axis=2) / step
    i, j, k = np.indices((3, 3, 3)).reshape(3, -1)
    first = np.ravel_multi_index(center.T, shape)
    col = (first[:, None] + np.ravel_multi_index((i, j, k), shape)).astype("i")
    n = int(np.prod(shape))
    # Riders share a mesh with reins, chain and horse. Protect all rigid pieces.
    dom = actor.j[np.arange(len(p)), actor.w.argmax(1)]
    fixed = np.isin(
        dom,
        [
            j
            for j, node in enumerate(actor.ids)
            if actor.nodes[node].name.endswith(("Hand", "Hoof", "ToeBase", "Foot"))
            or actor.nodes[node].name.startswith(("Rein", "Chain", "Handle"))
        ],
    )
    y = actor.skin(actor.transforms())[:, 1]
    enabled = np.zeros((n, 3), bool)
    enabled[col] = True
    enabled[col[fixed]] = False
    enabled[col[(y > y.max() - 1 / scale) | (y < y.min() + 1 / scale)]] = False
    indptr = np.arange(len(p) + 1, dtype="i") * 27

    def basis(axis=None):
        data = np.ones(col.shape, dtype="f")
        for d, off in enumerate((i, j, k)):
            data *= (dw if d == axis else w)[:, d, :][:, off]
        return csr_matrix((data.ravel(), col.ravel(), indptr), shape=(len(p), n))

    return enabled, basis


def surface(fast, rows, basis):
    """Sample triangles once. Backpropagate from the skinned mesh to bind space."""
    a = fast.m
    rng = np.random.default_rng(413)
    count = 12500 if fast.px < 75 else 18000
    tri, bc = sample(a.v, a.faces, rng, count)
    vertices, idx = np.unique(tri.ravel(), return_inverse=True)
    bary = csr_matrix(
        (bc.astype("f").ravel(), idx.ravel(), np.arange(count + 1) * 3),
        shape=(count, len(vertices)),
    )
    poses = []
    jac = []
    for _, m, _ in rows:
        skin = np.einsum("vk,vkij->vij", a.w[vertices], m[a.j[vertices], :3])
        poses.append(bary @ np.einsum("vij,vj->vi", skin, a.coords[vertices]))
        jac.append(skin[:, :, :3])
    jac = np.array(jac, "f")
    points = [np.array(poses)]
    weights = [np.full(count, 0.38, "f")]
    for j, node in enumerate(a.nodes):
        if not node.mesh:
            continue
        for prim in a.a.meshes[node.mesh].primitives:
            v = a.get(prim.attributes.POSITION)
            t, b = sample(v, a.get(prim.indices).reshape(-1, 3), rng, 300)
            rest = np.einsum("ij,ijk->ik", b, v[t])
            posed = []
            for _, m, _ in rows:
                tr = m[len(a.ids) + j, :3]
                posed.append(
                    rest @ tr[:, :3].T + tr[:, 3]
                    if tr[:, :3].any()
                    else np.full_like(rest, 1e4)
                )
            points.append(np.array(posed))
            weights.append(np.full(300, 0.28, "f"))
    base = np.array(np.concatenate(points, axis=1) * fast.zoom * 0.5, "f")
    design = basis()[vertices]

    def forward(ctrl):
        posed = np.einsum("pvij,vj->pvi", jac, design @ ctrl)
        result = base.copy()
        for out, delta in zip(result, posed, strict=True):
            out[:count] += bary @ delta
        return result

    def backward(g):
        pulled = np.array([bary.T @ row[:count] for row in g])
        return design.T @ np.einsum("pvij,pvi->vj", jac, pulled)

    return np.concatenate(weights), forward, backward


def solve(fast, rows, enabled, basis):
    weights, forward, backward = surface(fast, rows, basis)
    # At the half-opacity boundary, emphasize missed pixels by 1.6x to
    # match the foreground IoU gradient of a typical 0.63-overlap pose.
    target = targets(rows) * np.float32(1.3)
    ctrl = np.zeros(enabled.shape, "f")

    def objective(x):
        ctrl[enabled] = x
        loss, g = silhouette_loss(forward(ctrl), weights, target)
        reg = 0.40
        grad = backward(g)[enabled].astype(float) / len(rows) + 2 * reg * x
        return loss / len(rows) + reg * (x @ x), grad

    result = minimize(
        objective,
        np.zeros(enabled.sum()),
        jac=True,
        method="L-BFGS-B",
        bounds=[(-0.95, 0.95)] * enabled.sum(),
        options={"maxiter": 8, "ftol": 1e-7},
    )
    if not np.isfinite(result.fun):
        raise ValueError("Nonfinite lattice fit")
    ctrl[enabled] = result.x
    return ctrl


def prepare(bank, src, dest):
    """Accept only improvements on held-out clips. Run from output/cast."""
    start = time.monotonic()
    src, dest = Path(src), Path(dest)
    if src.resolve() == dest.resolve() or (dest.exists() and src.samefile(dest)):
        raise ValueError("Use a separate output GLB")
    dest.parent.mkdir(parents=True, exist_ok=True)
    actions = _catalog()[bank]["actions"]
    skip = {a for a, _ in holdout(actions)}
    plan = {
        "WaitingUpright": 1,
        "WalkingUpright": 3,
        "RunningUpright": 3,
        "WaitingSword": 1,
        "WalkingSword": 2,
        "WalkingCrouched": 2,
        "StrikingLeftSword": 2,
        "ParryingSword": 1,
        "BeingHitSword": 1,
        "StrafingLeftSword": 2,
        "WaitingCrouched": 1,
        "TransitionRaisingSword": 1,
    }
    train = {
        name: n
        for name, n in plan.items()
        if name not in skip and name in actions and actions[name]["directions"] == 16
    }
    check = {name: 1 for name in sorted(skip)}
    if len(train) < 3:
        shutil.copyfile(src, dest)
        return {"bank": bank, "accepted": False, "reason": "Too few motions"}
    actor, doc = subset(src, tuple(train) + tuple(check))
    fast = Fast(bank, height(bank), 1, model=actor)
    training = observations(fast, bank, train)
    validation = observations(fast, bank, check)
    enabled, basis = lattice(actor, fast.zoom / 2)
    if not enabled.any() or not training or not validation:
        shutil.copyfile(src, dest)
        return {
            "bank": bank,
            "accepted": False,
            "reason": "No usable lattice or pose data",
        }
    c = solve(fast, training, enabled, basis)
    delta = basis() @ c
    c /= fast.zoom / 2
    tangent = np.stack([basis(i) @ c for i in range(3)], axis=2)

    def normals(v):
        a, b, d = v[actor.faces].transpose(1, 0, 2)
        return np.cross(b - a, d - a)

    # Scale the entire smooth field down together if local volume compression
    # or thin triangles make the full solution unsafe.
    old = normals(actor.v)
    for factor in (1.0, 0.8, 0.6, 0.4):
        grad = np.eye(3) + factor * tangent
        revised = (actor.v + factor * delta / (fast.zoom / 2)).astype("f")
        safe = np.linalg.det(grad).min() > 0.56 and np.all(
            np.sum(old * normals(revised), axis=1) >= 0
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
        "max_px": float(factor * np.linalg.norm(delta, axis=1).max()),
        "det": float(np.linalg.det(grad).min()),
    }
