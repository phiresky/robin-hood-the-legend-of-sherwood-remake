"""Refine one rig against visible mesh contours at multiple animation keys.

Run in output/cast with the repository and this folder on PYTHONPATH.
For example, to fit the pilot use

    python "$tools/contour_shape.py" ../inverse/models ../phase2/geometry \
        Crossbowman00 RobinHood LittleJohn Knight03

Omit the bank names to process the entire roster. Each output JSON reports
the trial even if its GLB was rejected. In that case the output GLB keeps
the input unchanged.
"""

import argparse
import json
import shutil
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy import ndimage as nd
from scipy.optimize import minimize
from scipy.sparse import csr_matrix

from carryfit import subset
from fastbake import Fast, height
from pixel_shape import lattice
from reconstruct_color import _projector
from reconstruct_score import _catalog
from reconstruct_score import sample as holdout
from reconstruct_shape import observations, score
from sequence_fit import cameras
from shape_fit import store


def split(actions, refinement=None):
    """Sample across the full motion library with separate held-out poses."""
    test = {a: 1 for a, _ in holdout(actions)}
    names = [
        a
        for a, info in sorted(actions.items())
        if a not in test
        and a != "WaitingHidden"
        and (
            refinement is None
            or not a.startswith(
                ("WaitingHidden", "BeingCarried", "BeingDropped", "BeingLifted")
            )
        )
        and info["directions"] == 16
        and info["poses"] > 0
    ]
    rng = np.random.default_rng(3502 + (refinement or 0))
    rng.shuffle(names)
    train = {a: 1 for a in names[: 30 if refinement is None else 62]}
    return train, test


def edge_offsets(mask, x0, y0, x, y, normals, side):
    """Sample signed sprite distances on the 2x raster at its world anchor."""
    pad = np.pad(mask, 6)
    sdf = nd.distance_transform_edt(pad) - nd.distance_transform_edt(~pad)
    sdf -= 0.5 * np.sign(sdf)
    pixel = np.column_stack((x, y)) + 0.5 - side / 2 + 0.5 * normals
    uv = pixel / 2 + np.array([5.5 - x0, 5.5 - y0])
    return nd.map_coordinates(sdf, uv[:, ::-1].T, order=1, cval=-6)


def constraints(fast, rows, *, selected=None):
    """Linearize displacement normal to each visible contour in bind space."""
    model = fast.m
    nf = len(model.faces)
    if not np.array_equal(fast.faces[:nf], model.faces):
        raise ValueError("Unexpected body mesh order")
    # Face IDs start at one, with zero reserved for the background.
    if selected is None:
        faces, weights, bones = model.faces, model.w, model.j
    else:
        if (
            selected.shape != (len(fast.faces) + 1,)
            or selected.dtype != bool
            or selected[0]
        ):
            raise ValueError("Expected a visible-face mask excluding background")
        faces, weights, bones = fast.faces, fast.weights, fast.bones
    side = 384
    hits = np.empty((16, side, side, 5), "f")
    projection = cameras().reshape(16, 2, 3)
    for _, m, views in rows:
        _projector().project_surface(
            len(fast.v),
            len(fast.faces),
            *(a.ctypes.data for a in (fast.v, fast.faces, fast.bones, fast.weights, m)),
            fast.zoom,
            side,
            hits.ctypes.data,
        )
        for d, (hit, (mask, x0, y0)) in enumerate(zip(hits, views, strict=True)):
            face = hit[:, :, 0]
            occupied = face > 0
            border = (
                occupied
                & ~nd.binary_erosion(occupied)
                & ((face <= nf) if selected is None else selected[face.astype(int)])
            )
            y, x = np.nonzero(border)
            if not len(y):
                continue
            # Estimate the outward normal from adjacent pixels on the resolved
            # depth buffer. Attached objects occlude the fitted surface.
            nx = -nd.sobel(occupied.astype("f"), axis=1)[y, x]
            ny = -nd.sobel(occupied.astype("f"), axis=0)[y, x]
            mag = np.hypot(nx, ny).clip(min=1)
            normals = np.column_stack((nx / mag, ny / mag))
            # Signed distance in native pixels, positive inside the sprite.
            # Sample at the half-subsample edge beyond the visible pixel.
            requested = edge_offsets(mask, x0, y0, x, y, normals, side)
            idx, u, v = hit[y, x, :3].T
            tri = faces[idx.astype(int) - 1]
            bary = np.column_stack((1 - u - v, u, v))
            # Project every skinned corner of the visible triangle independently.
            skin = np.einsum("ntk,ntkij->ntij", weights[tri], m[bones[tri], :3, :3])
            jac = np.einsum("ni,ntij,nt->ntj", normals @ projection[d], skin, bary)
            yield tri, jac, requested


def solve(fast, rows, enabled, basis, penalty=4):
    samples = list(constraints(fast, rows))
    if not samples:
        raise ValueError("No visible body contours")
    tri, jac, residual = (np.concatenate(v) for v in zip(*samples, strict=True))
    del samples
    n = len(residual)
    col = (tri[:, :, None] * 3 + np.arange(3)).ravel()
    operator = csr_matrix(
        (jac.ravel(), col, np.arange(n + 1) * 9), shape=(n, 3 * len(fast.m.v))
    )
    design = basis()
    controls = np.zeros(enabled.shape, "f")
    strain = [basis(i)[::16] / (fast.zoom / 2) for i in range(3)]
    goal = np.clip(residual, -1.7, 1.7).astype("f")
    # Ignore distant mismatches such as absent props and disocclusions.
    w = np.minimum(1, 2.0 / np.maximum(np.abs(residual), 1)).astype("f") ** 2
    w *= 30 / len(rows)

    def objective(x):
        controls[enabled] = x
        diff = operator @ (design @ controls).ravel() - goal
        value = 0.5 * np.dot(w * diff, diff) + 1.5 * (x @ x)
        g = design.T @ ((operator.T @ (w * diff)).reshape(-1, 3))
        for op in strain:
            a = op @ controls
            value += penalty * np.sum(a * a)
            g += 2 * penalty * (op.T @ a)
        return value, g[enabled].astype(float) + 3 * x

    result = minimize(
        objective,
        np.zeros(enabled.sum()),
        jac=True,
        method="L-BFGS-B",
        bounds=[(-1.5, 1.5)] * enabled.sum(),
        options={"maxiter": 16},
    )
    if not np.isfinite(result.fun):
        raise ValueError("Nonfinite contour fit")
    controls[enabled] = result.x
    return controls, n


def unsafe_faces(reference, normal):
    """Measure accumulated area and orientation changes from the initial mesh."""
    area = np.linalg.norm(reference, axis=1)
    current = np.linalg.norm(normal, axis=1)
    return (area > 1e-10) & (
        (current < area * 0.49)
        | (current > area * 1.78)
        | ((reference * normal).sum(1) < area * current * 0.75)
    )


def prepare(bank, src, dest, *, initial=None, refinement=None):
    start = time.monotonic()
    src, dest = Path(src), Path(dest)
    if src.resolve() == dest.resolve() or (dest.exists() and dest.samefile(src)):
        raise ValueError("Use a separate output GLB")
    dest.parent.mkdir(parents=True, exist_ok=True)
    train, test = split(_catalog()[bank]["actions"], refinement)
    if len(train) < 3 or not test:
        shutil.copyfile(src, dest)
        return {"bank": bank, "accepted": False, "reason": "Too few motions"}
    actor, doc = subset(src, tuple(train) + tuple(test))
    fast = Fast(bank, height(bank), 1, model=actor)
    training = observations(fast, bank, train)
    validation = observations(fast, bank, test)
    scale = fast.zoom / 2
    step = 3.0 if bank.startswith("Knight") else 2.25
    enabled, basis = lattice(actor, scale * 4.5 / step)
    if initial is not None:
        # Keep all glove influences unchanged, even weak weights at the cuffs.
        region = [
            i
            for i, n in enumerate(actor.ids)
            if "Hand" in actor.nodes[n].name or "Curl" in actor.nodes[n].name
        ]
        lock = (np.isin(actor.j, region) & (actor.w > 0)).any(1)
        enabled[basis()[lock].indices] = False
    if not enabled.any() or not training or not validation:
        shutil.copyfile(src, dest)
        return {"bank": bank, "accepted": False, "reason": "No usable field"}
    c, n = solve(fast, training, enabled, basis, 11 if initial is not None else 4)
    c /= scale

    def normals(v):
        a, b, d = v[actor.faces].transpose(1, 0, 2)
        return np.cross(b - a, d - a)

    old = normals(actor.v)
    op = basis()
    if initial is not None:
        reference = normals(initial)
        # Attenuate only the lattice controls influencing stretched faces.
        # A global line search below checks the resulting field again.
        for _ in range(16):
            candidate = (actor.v + op @ c).astype("f")
            unsafe = unsafe_faces(reference, normals(candidate))
            if not unsafe.any():
                break
            affected = np.unique(op[np.unique(actor.faces[unsafe])].indices)
            c[affected] *= 0.66
    delta = op @ c
    tangent = np.stack([basis(i) @ c for i in range(3)], axis=2)
    for factor in (1.0, 0.8, 0.6, 0.4, 0.2):
        grad = np.eye(3) + factor * tangent
        revised = (actor.v + factor * delta).astype("f")
        det = np.linalg.det(grad)
        safe = (
            det.min() > 0.56
            and det.max() < 1.8
            and np.all(np.sum(old * normals(revised), axis=1) >= 0)
            and (initial is None or not unsafe_faces(reference, normals(revised)).any())
        )
        if safe:
            break
    before = score(fast, validation, actor.v)[:, :, 0]
    after = score(fast, validation, revised)[:, :, 0]
    gain = after - before
    accepted = bool(safe and gain.mean() > 0.0004 and gain.mean(1).min() > -0.012)
    if accepted:
        store(dest, actor, doc, revised, grad)
    else:
        shutil.copyfile(src, dest)
    return {
        "bank": bank,
        "accepted": accepted,
        "safe": bool(safe),
        "before": float(before.mean()),
        "after": float(after.mean()),
        "minimum": float(gain.mean(1).min()),
        "training": 16 * len(training),
        "validation": 16 * len(validation),
        "samples": n,
        "factor": factor,
        "det": float(det.min()),
        "max_px": float(scale * factor * np.linalg.norm(delta, axis=1).max()),
        "seconds": round(time.monotonic() - start, 2),
    }


def refine(bank, src, dest, rounds, *, reference=None, first_round=0):
    if (
        rounds < 1
        or first_round < 0
        or src.resolve() == dest.resolve()
        or (dest.exists() and dest.samefile(src))
    ):
        raise ValueError("Use positive rounds and a separate output")
    if first_round and reference is None:
        raise ValueError("A resumed fit needs the initial mesh for face checks")
    dest.parent.mkdir(exist_ok=True, parents=True)
    actor, _ = subset(src, ("",))
    if reference is not None:
        if dest.resolve() == reference.resolve() or (
            dest.exists() and dest.samefile(reference)
        ):
            raise ValueError("Do not overwrite the initial mesh")
        original, _ = subset(reference, ("",))
        if actor.v.shape != original.v.shape or not np.array_equal(
            actor.faces, original.faces
        ):
            raise ValueError("Initial and current mesh topology differ")
        actor = original
    initial = actor.v.copy()
    results = []
    with TemporaryDirectory() as work:
        for i in range(rounds):
            path = Path(work) / str(i) / dest.name
            result = prepare(
                bank, src, path, initial=initial, refinement=first_round + i
            )
            results.append(result)
            src = path
            if not result["accepted"]:
                break
        shutil.copyfile(src, dest)
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("models", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("banks", nargs="*")
    p.add_argument(
        "--refine-rounds",
        type=int,
        help="Fit successive batches with fixed gloves and cumulative face checks",
    )
    p.add_argument(
        "--reference",
        type=Path,
        help="Initial models directory before the first shape pass",
    )
    p.add_argument(
        "--first-round",
        type=int,
        default=0,
        help="First training batch, starting at zero",
    )
    args = p.parse_args()
    if (args.reference or args.first_round) and args.refine_rounds is None:
        p.error("Resuming a fit requires --refine-rounds")
    for bank in args.banks or sorted(_catalog()):
        name = bank + ".glb"
        if args.refine_rounds is None:
            result = prepare(bank, args.models / name, args.output / name)
        else:
            result = refine(
                bank,
                args.models / name,
                args.output / name,
                args.refine_rounds,
                reference=args.reference / name if args.reference else None,
                first_round=args.first_round,
            )
        (args.output / (bank + ".json")).write_text(json.dumps(result, indent=2))
        print(json.dumps(result), flush=True)
