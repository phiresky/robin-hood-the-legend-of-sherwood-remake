"""Couple the crossbow and both arms using sleeve and wood pixels in sixteen views."""

import argparse
from functools import partial
from pathlib import Path

import numpy as np
from scipy.ndimage import distance_transform_edt, gaussian_filter
from scipy.optimize import minimize
from scipy.spatial.transform import Rotation

from batches import height, reference_height
from inverse_pose import _differences
from pixel_pose import COUNT, SIDES, _cross, _linearize, _surface, _world
from reconstruct_bow import _crossbow
from reconstruct_score import _reference
from repair_cast import refit
from sequence_fit import cameras, masks
from spatial_splat import Renderer

ACTIONS = {
    "WaitingUpright",
    "WalkingUpright",
    "RunningUpright",
    "WalkingAlerted",
    "WaitingAlerted",
}


def cues(bank, clip, size):
    cost = np.zeros((2, len(clip.extras["frames"]), 16, size, size), "f")
    for k in range(cost.shape[1]):
        for d in range(16):
            rgb, m, x, y = _reference(bank, clip.extras["actionId"], d, k)
            r, g, b = rgb.astype(float).transpose(2, 0, 1)
            for layer, target in zip(
                cost,
                [
                    (b > 160) & (b >= r) & (g > 145),
                    (r - b > 62) & (r - g > 21) & (g - b > 18),
                ],
                strict=True,
            ):
                yy, xx = np.nonzero(target & m)
                if len(xx) < 4:
                    continue
                img = layer[k, d]
                img[yy + y + size // 2, xx + x + size // 2] = 1
                dist = distance_transform_edt(img == 0)
                img[:] = gaussian_filter(1 - np.exp(-(dist**2) / 17), 0.7)
    return cost


def lookup(points, cost, axes):
    n, m, _ = points.shape
    size = cost.shape[-1]
    uv = (points @ axes.T).reshape(n, m, 16, 2).transpose(0, 2, 1, 3) + size / 2 - 0.5
    uv = np.clip(uv, 0, size - 1.001)
    ij = uv.astype(int)
    i, j = ij.transpose(3, 0, 1, 2)
    x, y = (uv - ij).transpose(3, 0, 1, 2)
    a = np.arange(n)[:, None, None]
    b = np.arange(16)[None, :, None]
    p = cost[a, b, j, i]
    dx = cost[a, b, j, i + 1] - p
    dy = cost[a, b, j + 1, i] - p
    mix = cost[a, b, j + 1, i + 1] - p - dx - dy
    val = (p + dx * x + dy * y + mix * x * y).sum()
    grad = np.stack([dx + mix * y, dy + mix * x], axis=-1) * (
        (uv > 0) & (uv < size - 1.001)
    )
    return val, grad.transpose(0, 2, 1, 3).reshape(n, m, 32) @ axes


def rigid(arm):
    return np.concatenate(
        [
            _cross(arm).transpose(0, 2, 1, 3),
            np.broadcast_to(np.eye(3)[:, None, :], (len(arm), 3, arm.shape[1], 3)),
        ],
        1,
    )


def hook(bank, clip, actor, tr, original, *, render, strength, iterations):
    grip = None
    # Longer alert adjustments separate the lean-out transition from its entry.
    passes = min(iterations, 2) if clip.name == "WaitingAlerted" else iterations
    for _ in range(passes):
        grip = update(bank, clip, actor, tr, render, strength, grip)
    _crossbow(clip.name, tr, len(clip.extras["frames"]))


def update(bank, clip, actor, tr, render, strength, grip):
    original = {key: value.copy() for key, value in tr.items()}
    n = len(clip.extras["frames"])
    world = _world(actor, tr, n)
    scale = height(bank) / reference_height(actor.a.asset.extras, np.ptp(actor.v[:, 1]))
    joints = [side + part for side in SIDES for part in ("Shoulder", "Arm", "ForeArm")]
    lut, props = _surface(actor)
    body, jac, pos, contact = _linearize(actor, world, joints, scale, lut)
    origin = tr["Crossbow", "translation"][:n] * scale
    rot = Rotation.from_quat(tr["Crossbow", "rotation"][:n])
    dim = tr["Crossbow", "scale"][:n]
    if not dim.all():
        raise ValueError(clip.name)
    offset = (props["Crossbow"] * scale * dim[:, None, :]) @ rot.as_matrix().transpose(
        0, 2, 1
    )
    base = np.concatenate([body, origin[:, None] + offset], 1)
    p = len(joints) * 3 + 6
    matrix = np.zeros((n, p, base.shape[1], 3), "f")
    matrix[:, :-6, :COUNT] = jac[:, :-3]
    matrix[:, -6:, COUNT:] = rigid(offset)
    matrix = matrix.reshape(n, p, -1)
    wrist = pos[:, :2] - origin[:, None]
    if grip is None:
        grip = wrist @ rot.as_matrix()
    target = grip @ rot.as_matrix().transpose(0, 2, 1)
    drift = (wrist - target).reshape(n, 6, 1)
    constraint = np.concatenate([contact[:, :-3, :2], -rigid(wrist)], 1).reshape(
        n, p, 6
    )
    sigma = np.repeat([0.07, 0.15, 0.18] * 2 + [0.15, 1.9], 3)
    # Whiten the pose prior, including a tight wrist-to-stock attachment.
    precision = np.diag(sigma**-2) + 1600 * constraint @ constraint.transpose(0, 2, 1)
    inv = np.linalg.inv(np.linalg.cholesky(precision))
    pull = 1600 * inv @ constraint @ drift
    weights = np.full(base.shape[1], 0.68, "f")
    weights[COUNT:] = 0.41
    images = masks(bank, clip)
    fields = cues(bank, clip, images.shape[-1])
    bones = [list(actor.ids).index(actor.names[s + "ForeArm"]) for s in SIDES]
    sleeve = np.flatnonzero(lut.reshape(-1, 4, COUNT)[bones, 3].sum(0) > 0.55)
    axes = cameras().reshape(-1, 3)
    smooth = _differences(clip)

    def objective(raw):
        u = raw.reshape(n, 1, p)
        step = (u @ inv).reshape(n, p)
        points = base + (step.astype("f")[:, None] @ matrix).reshape(base.shape)
        energy, g = render(points, weights, images)
        for mask, cost, w in [
            (sleeve, fields[0], 0.85),
            (slice(COUNT, None), fields[1], 1.0),
        ]:
            val, grad = lookup(points[:, mask], cost, axes)
            energy += w * strength * val
            g[:, mask] += w * strength * grad
        grad = (matrix @ g.reshape(n, -1, 1))[:, :, 0]
        penalty = 3 * (smooth @ step) / sigma**2
        energy += float(raw @ pull.ravel())
        energy += 0.5 * (raw @ raw + np.sum(penalty * step))
        return energy, raw + pull.ravel() + (inv @ (grad + penalty)[:, :, None]).ravel()

    result = minimize(
        objective, np.zeros(n * p), jac=True, method="L-BFGS-B", options={"maxiter": 35}
    )
    if not np.isfinite(result.fun):
        raise ValueError(clip.name)
    step = (result.x.reshape(n, 1, p) @ inv).reshape(n, -1, 3)
    parent = {c: i for i, node in enumerate(actor.nodes) for c in node.children}
    ratio = max(
        1,
        np.linalg.norm(step[:, :-1], axis=2).max() / 0.25,
        np.linalg.norm(step[:, -1], axis=1).max() / 3,
    )
    for _ in range(10):
        move = step / ratio
        for j, name in enumerate(joints):
            axis = world[:, parent[actor.names[name]], :3, :3]
            delta = (
                np.linalg.solve(axis, move[:, j, :, None])[:, :, 0]
                * np.linalg.norm(axis[:, :, 0], axis=1)[:, None]
            )
            key = name, "rotation"
            tr[key][:n] = (
                Rotation.from_rotvec(delta) * Rotation.from_quat(original[key][:n])
            ).as_quat()
        turn = Rotation.from_rotvec(move[:, -2])
        center = origin + move[:, -1]
        updated = _world(actor, tr, n)
        actual = (
            updated[:, [actor.names[s + "Hand"] for s in SIDES]][:, :, :3, 3] * scale
        )
        residual = (
            actual - center[:, None] - target @ turn.as_matrix().transpose(0, 2, 1)
        )
        shift = residual.mean(1)
        center += shift
        error = np.linalg.norm(residual - shift[:, None], axis=2).max()
        if error < 0.4:
            break
        ratio *= 1.35
    else:
        raise ValueError("Grips failed")
    tr["Crossbow", "translation"][:n] = center / scale
    tr["Crossbow", "rotation"][:n] = (turn * rot).as_quat()
    print(clip.name, ratio, error, np.mean(move[:, -1], axis=0), flush=True)
    return grip


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--strength", type=float, default=3.0)
    parser.add_argument("--iterations", type=int, choices=range(1, 7), default=3)
    a = parser.parse_args()
    a.dest.mkdir(parents=True, exist_ok=True)
    render = Renderer()
    try:
        refit(
            a.src,
            a.dest / a.src.name,
            only=ACTIONS,
            isolated=True,
            hook=partial(
                hook, render=render, strength=a.strength, iterations=a.iterations
            ),
        )
    finally:
        render.close()
