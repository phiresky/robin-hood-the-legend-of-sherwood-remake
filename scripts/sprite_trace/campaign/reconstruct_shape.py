"""Fit one smooth bind-space correction through multiple frozen animation poses.

Run from output/cast with the repository and this directory on PYTHONPATH.
The validation renderer uses complete meshes, including rigid attachments.
"""

import argparse
import json
import shutil
import time
from pathlib import Path

import numpy as np
from carryfit import subset
from fastbake import Fast, height
from fidelity import embedded_frames, load, overlap
from repair_guards import VIEWER
from scipy.ndimage import distance_transform_edt
from scipy.optimize import minimize
from sequence_fit import sample, silhouette_loss
from shape_fit import PARTS, Field, store

TRAIN = {
    "WaitingUpright": 1,
    "WalkingUpright": 4,
    "RunningUpright": 3,
    "WaitingSword": 1,
    "WalkingSword": 2,
    "WalkingCrouched": 2,
}
CHECK = {
    "WalkingStairs": 3,
    "Turning": 2,
    "ClimbingLadderUp": 2,
    "ExtractingArrowUpright": 2,
    "WalkingBackwardsSword": 2,
    "StrafingRightSword": 2,
    "StrikingRightSword": 2,
    "WaitingCrouched": 1,
    "Pointing": 1,
    "Weeping": 1,
    "Sitting": 1,
}
LIMIT = np.array([0.085, 0.115, 0.145, 0.11, 0.14])


def observations(fast, bank, plan):
    rows = []
    for action, count in plan.items():
        clip = fast.clips.get(action)
        if clip is None:
            continue
        key = clip.extras["actionId"]
        frames = embedded_frames(VIEWER, bank, key)
        n = len(clip.extras["frames"])
        if len(frames) != 16 or any(len(row) != n for row in frames):
            raise ValueError(f"{bank}/{action}: inconsistent views")
        chosen = set(((np.arange(count) + 0.5) * n / count).astype(int))
        for k, matrix in enumerate(fast.matrices(action, n)):
            if k not in chosen:
                continue
            views = []
            for d, row in enumerate(frames):
                x, y, _ = row[k]
                mask = load((VIEWER, bank, key, d, k, x, y))[1]
                views.append((mask, round(x), round(y)))
            rows.append((action, matrix, views))
    return rows


def targets(rows):
    radius = (
        max(
            max(-x, -y, x + m.shape[1], y + m.shape[0])
            for _, _, views in rows
            for m, x, y in views
        )
        + 4
    )
    target = np.zeros((len(rows), 16, radius * 2, radius * 2), "f")
    for batch, (_, _, views) in zip(target, rows, strict=True):
        for img, (m, x, y) in zip(batch, views, strict=True):
            i, j = y + radius, x + radius
            img[i : i + m.shape[0], j : j + m.shape[1]] = m
    return target


def basis(actor):
    """Independent width/depth fields for head, torso, arms, hips and legs."""
    field = Field(actor)
    # Lock an entire cubic interpolation footprint around each gripping hand.
    dominant = actor.j[np.arange(len(actor.v)), actor.w.argmax(1)]
    hands = np.isin(
        dominant,
        [j for j, i in enumerate(actor.ids) if actor.nodes[i].name.endswith("Hand")],
    )
    if not hands.any():
        raise ValueError("Missing humanoid hand weights")
    free = np.ones(field.fields.shape[2:], bool)
    free[tuple(field.grid[:, hands].round().astype(int))] = False
    fade = np.clip((distance_transform_edt(free) - 3.5) / 3, 0, 1)
    field.fields *= fade * fade * (3 - 2 * fade)
    split = np.zeros((len(PARTS), 2, *field.fields.shape[1:]))
    for d in (0, 1):
        split[:, d, d] = field.fields[:, d] * LIMIT[:, None, None, None]
    field.fields = split.reshape(-1, *field.fields.shape[1:])
    field.basis = np.array([field.sample(f) for f in field.fields])
    if np.any(field.basis[:, hands]):
        raise ValueError("Unexpected grip displacement")
    return field


def samples(fast, field, rows):
    """Skin the position and all basis vectors before barycentric sampling."""
    actor = fast.m
    rng = np.random.default_rng(1263)
    count = 12500
    tri, bc = sample(actor.v, actor.faces, rng, count)
    vertices, idx = np.unique(tri.ravel(), return_inverse=True)
    idx = idx.reshape(tri.shape)
    # Homogeneous coordinates carry translation only for the base surface.
    shapes = np.zeros((len(vertices), 4, len(field.basis) + 1), "f")
    shapes[:, :, 0] = actor.coords[vertices]
    shapes[:, :3, 1:] = field.basis[:, vertices].transpose(1, 2, 0)
    pixel_scale = fast.zoom / 2
    poses = []
    for _, matrix, _ in rows:
        skin = np.einsum(
            "vk,vkij->vij", actor.w[vertices], matrix[actor.j[vertices], :3]
        )
        posed = (skin @ shapes)[idx]
        poses.append(np.einsum("ij,ijkp->ikp", bc.astype("f"), posed) * pixel_scale)
    body = np.stack(poses)
    # Include rigid equipment in the opacity calculation but keep it fixed.
    points = [body[:, :, :, 0]]
    weights = [np.full(count, 0.35, "f")]
    for j, node in enumerate(actor.nodes):
        if node.mesh is None or node.mesh == 0:
            continue
        for prim in actor.a.meshes[node.mesh].primitives:
            v = actor.get(prim.attributes.POSITION)
            faces = actor.get(prim.indices).reshape(-1, 3)
            ids, b = sample(v, faces, rng, 320)
            rest = np.einsum("ij,ijk->ik", b, v[ids])
            prop = []
            for _, m, _ in rows:
                t = m[len(actor.ids) + j, :3]
                if not t[:, :3].any():
                    prop.append(np.full_like(rest, 1e4))
                else:
                    prop.append((rest @ t[:, :3].T + t[:, 3]) * pixel_scale)
            points.append(np.array(prop, "f"))
            weights.append(np.full(320, 0.28, "f"))
    return (
        np.concatenate(points, axis=1),
        np.concatenate(weights),
        np.ascontiguousarray(body[:, :, :, 1:]),
    )


def solve(fast, field, rows):
    base, weights, jac = samples(fast, field, rows)
    # For intersection I and union U, the IoU gradient at a foreground
    # pixel has magnitude 1/U, versus I/U² outside. At opacity 0.5 the
    # squared splat residual has that ratio for this foreground target.
    iou = score(fast, rows, fast.m.v)[:, :, 0].mean()
    target = targets(rows) * np.float32(0.5 + 0.5 / np.clip(iou, 0.52, 0.95))
    n = jac.shape[1]
    matrix = jac.reshape(-1, jac.shape[-1])

    def objective(x):
        pts = base.copy()
        pts[:, :n] += (matrix @ x.astype("f")).reshape(jac.shape[:3])
        loss, g = silhouette_loss(pts, weights, target)
        grad = matrix.T @ g[:, :n].reshape(-1)
        # Keep dimensions close to the source rig and discourage flat limbs.
        diff = x[::2] - x[1::2]
        energy = 2 * x @ x + 2 * diff @ diff
        penalty = 4 * x + 4 * np.column_stack((diff, -diff)).ravel()
        return loss / len(rows) + energy, grad.astype(float) / len(rows) + penalty

    start = np.zeros(matrix.shape[1])
    result = minimize(
        objective,
        start,
        jac=True,
        method="L-BFGS-B",
        bounds=[(-1.0, 1.0)] * len(start),
        options={"maxiter": 18, "ftol": 1e-7},
    )
    if not np.isfinite(result.fun):
        raise ValueError("Nonfinite silhouette fit")
    return result.x


def score(fast, rows, v):
    """Evaluate native-scale silhouettes at their stored world anchors."""
    fast.v[: len(v), :3] = v
    result = []
    for _, matrix, views in rows:
        for (raw, w, h, x, y), (mask, u, t) in zip(
            fast.render(matrix), views, strict=True
        ):
            fg = np.frombuffer(raw, "u1").reshape(h, w, 3)[:, :, 0] > 0
            shared = overlap(mask, fg, x - u, y - t)
            size = mask.sum()
            result.append(
                (shared / (size + fg.sum() - shared), abs(fg.sum() / size - 1))
            )
    return np.array(result).reshape(len(rows), 16, 2)


def prepare(bank, src, dest):
    """Copy the input through unchanged unless unseen actions improve."""
    start = time.monotonic()
    src, dest = Path(src), Path(dest)
    if src.resolve() == dest.resolve() or (dest.exists() and src.samefile(dest)):
        raise ValueError("Use a separate output GLB")
    dest.parent.mkdir(parents=True, exist_ok=True)
    actor, doc = subset(src, tuple(TRAIN) + tuple(CHECK))
    if bank.startswith("Knight") or not actor.a.animations:
        shutil.copyfile(src, dest)
        return {
            "bank": bank,
            "accepted": False,
            "reason": "Mounted rig or no standard motion rows",
        }
    fast = Fast(bank, height(bank), 1, model=actor)
    if not np.array_equal(fast.v[: len(actor.v), :3], actor.v):
        raise ValueError("Expected skinned body first")
    train = observations(fast, bank, TRAIN)
    check = observations(fast, bank, CHECK)
    if len(train) < 5 or len(check) < 4:
        shutil.copyfile(src, dest)
        return {
            "bank": bank,
            "accepted": False,
            "reason": "Insufficient independent motion samples",
        }
    field = basis(actor)
    coeff = solve(fast, field, train)
    v = field.deform(coeff)
    grad = field.gradient(coeff)
    before = score(fast, check, actor.v)
    after = score(fast, check, v)
    delta = after - before

    def normals(vertices):
        a, b, c = vertices[actor.faces].transpose(1, 0, 2)
        return np.cross(b - a, c - a)

    safe = np.linalg.det(grad).min() > 0.45 and np.all(
        np.sum(normals(actor.v) * normals(v.astype("f")), axis=1) >= 0
    )

    accepted = bool(
        safe
        and delta[:, :, 0].mean() > 0.001
        and delta[:, :, 1].mean() < 0.01
        and delta[:, :, 0].mean(1).min() > -0.018
    )
    if accepted:
        store(dest, actor, doc, v, grad)
    else:
        shutil.copyfile(src, dest)
    return {
        "bank": bank,
        "accepted": accepted,
        "safe": bool(safe),
        "seconds": round(time.monotonic() - start, 2),
        "training": 16 * len(train),
        "validation": 16 * len(check),
        "before": before.mean((0, 1)).round(5).tolist(),
        "after": after.mean((0, 1)).round(5).tolist(),
        "coeff": dict(
            zip(
                PARTS,
                (coeff.reshape(-1, 2) * LIMIT[:, None]).round(4).tolist(),
                strict=True,
            )
        ),
        "minimum": float(delta[:, :, 0].mean(1).min()),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", type=Path, nargs="+")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    for path in args.models:
        print(json.dumps(prepare(path.stem, path, args.out / path.name)), flush=True)
