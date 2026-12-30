"""Simultaneous orthographic silhouette and temporal fitting for humanoid rigs."""

import ctypes as ct
import subprocess
import tempfile
from functools import cache, lru_cache
from pathlib import Path

import numpy as np
from scipy.optimize import minimize
from scipy.spatial.transform import Rotation
from scripts.sprite_trace.campaign.temporal_audit import travel

from batches import height
from fidelity import embedded_frames, load
from repair_guards import VIEWER


@cache
def kernel():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "splat.so"
        subprocess.run(
            [
                "g++",
                "-shared",
                "-fPIC",
                "-O3",
                "-std=c++17",
                "-o",
                str(path),
                str(Path(__file__).with_name("splat.cpp")),
            ],
            check=True,
        )
        loss = ct.CDLL(str(path)).loss
        loss.restype = ct.c_double
        loss.argtypes = [ct.c_int] * 4 + [ct.c_void_p] * 5
        return loss


def cameras():
    a = (8 - np.arange(16)) * np.pi / 8
    c, s = np.cos(a), np.sin(a)
    tilt = np.radians(33)
    return np.column_stack(
        (c, 0 * c, s, -np.sin(tilt) * s, -np.cos(tilt) + 0 * c, np.sin(tilt) * c)
    ).astype("f")


def silhouette_loss(points, weights, images):
    n, m = points.shape[:2]
    size = images.shape[-1]
    if (
        points.shape != (n, m, 3)
        or weights.shape != (m,)
        or images.shape != (n, 16, size, size)
        or size % 2
    ):
        raise ValueError("Mismatched surface, weights or directional masks")
    raw = [
        np.ascontiguousarray(v, dtype="f") for v in (cameras(), points, weights, images)
    ]
    grad = np.zeros_like(raw[1])
    val = kernel()(m, n, 16, size, *(v.ctypes.data for v in raw), grad.ctypes.data)
    return val, grad


def masks(bank, clip):
    """Share a single read-only reference stack between consecutive solvers."""
    return _masks(
        VIEWER, bank, clip.name, clip.extras["actionId"], len(clip.extras["frames"])
    )


@lru_cache(maxsize=1)
def _masks(viewer, bank, name, key, n):
    frames = embedded_frames(viewer, bank, key)
    if len(frames) != 16 or any(len(row) != n for row in frames):
        raise ValueError(f"{bank}/{name}: inconsistent source views")
    radius = 88
    images = np.zeros((n, 16, 2 * radius, 2 * radius), "f")
    for d, row in enumerate(frames):
        for k, (x, y, _) in enumerate(row):
            a = load((viewer, bank, key, d, k, x, y))[1]
            yy, xx = np.nonzero(a)
            yi, xi = yy + int(y) + radius, xx + int(x) + radius
            pad = max(
                0,
                -yi.min(),
                -xi.min(),
                yi.max() + 1 - 2 * radius,
                xi.max() + 1 - 2 * radius,
            )
            if pad:
                images = np.pad(images, ((0, 0), (0, 0), (pad, pad), (pad, pad)))
                yi += pad
                xi += pad
                radius += pad
            images[k, d, yi, xi] = 1
    images.setflags(write=False)
    return images


def sample(v, faces, rng, count):
    tri = v[faces]
    areas = np.linalg.norm(
        np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1
    ).astype(float)
    indices = rng.choice(len(tri), count, p=areas / areas.sum())
    coords = rng.dirichlet(np.ones(3), count)
    return faces[indices], coords


def smooth(x, loop):
    """Penalize rapid changes of the fitted offset, including the loop seam."""
    step = np.roll(x, -1, axis=0) - x
    if not loop:
        step[-1] = 0
    accel = np.roll(step, -1, axis=0) - step
    if not loop:
        accel[-2:] = 0
    g = step + 0.65 * (np.roll(accel, 1, axis=0) - accel)
    return 0.5 * (np.sum(step**2) + 0.65 * np.sum(accel**2)), np.roll(g, 1, axis=0) - g


def descendants(actor, j):
    yield j
    for child in actor.nodes[j].children:
        yield from descendants(actor, child)


def _rigid_props(actor, roots, poses, tracks, px, rng):
    """Sample independently movable props, using the scale in each world matrix."""
    for j in sorted(roots):
        node = actor.nodes[j]
        if node.mesh is None or node.mesh == 0 or (node.name, "scale") not in tracks:
            continue
        scales = tracks[node.name, "scale"][: len(poses)]
        if not np.all(np.abs(scales) > 1e-6):
            continue
        for prim in actor.a.meshes[node.mesh].primitives:
            v = actor.get(prim.attributes.POSITION)
            faces = actor.get(prim.indices).reshape(-1, 3)
            if not len(faces):
                continue
            inds, b = sample(v, faces, rng, 320)
            rest = np.einsum("ij,ijk->ik", b, v[inds])
            pos = poses[:, j, :3, 3] * px
            transformed = np.einsum("nij,kj->nki", poses[:, j, :3, :3], rest) * px
            yield node.name, pos, transformed


def repair(bank, clip, actor, tracks, original):
    n = len(clip.extras["frames"])
    loop = clip.extras["loop"]
    px = height(bank) / np.ptp(actor.v[:, 1])
    fields = masks(bank, clip)
    rng = np.random.default_rng(905)
    count = 3200
    tri, bc = sample(actor.v, actor.faces, rng, count)
    names = ["Hips", "Spine02", "Head"] + [
        s + j for s in ("Left", "Right") for j in ("Arm", "ForeArm", "UpLeg", "Leg")
    ]
    names = [a for a in names if (a, "rotation") in tracks]
    poses = np.stack(
        [actor.transforms({key: v[k] for key, v in original.items()}) for k in range(n)]
    )
    pivots = poses[:, :, :3, 3][:, [actor.names[j] for j in names]] * px
    # The rest skin is fixed during each local solve. Sum the influences of
    # descendants so a rotation affects the complete chain, including the hand.
    influence = np.zeros((len(actor.v), len(actor.ids)))
    np.add.at(influence, (np.arange(len(actor.v))[:, None], actor.j), actor.w)
    sets = [set(descendants(actor, actor.names[name])) for name in names]
    groups = np.array([[node in group for group in sets] for node in actor.ids], float)
    fraction = np.einsum("ij,ijk->ik", bc, (influence @ groups)[tri])
    base = np.array(
        [np.einsum("ij,ijk->ik", bc, actor.skin(m)[tri]) * px for m in poses]
    )
    weights = np.full(count, 0.40, "f")
    # Only independently posed scene roots can receive a world-space correction.
    # A hand-mounted item already follows its parent through the joint updates.
    roots = set(actor.a.scenes[0].nodes)
    props = list(_rigid_props(actor, roots, poses, original, px, rng))
    weights = np.r_[weights, np.full(320 * len(props), 0.24, "f")]
    markers = [
        actor.names[s + j]
        for s in ("Left", "Right")
        for j in ("Hand", "ToeBase", "Foot")
    ]
    anchors = poses[:, :, :3, 3][:, markers] * px
    marker_weights = np.array([[m in g for g in sets] for m in markers], float)
    # Parameters are world-axis infinitesimal rotations in radians plus
    # translation in sprite pixels. Work in a small trust region per clip.
    factors = np.array(
        [0.055 if j in ("Hips", "Spine02") else 0.09 for j in names]
        + [0.055] * len(props)
        + [0.8]
    )

    def jacobian(points, influences):
        jac = np.zeros((n, len(names) + len(props) + 1, 3, points.shape[1], 3), "f")
        for idx in range(len(names)):
            offset = (points - pivots[:, idx, None, :]) * influences[None, :, idx, None]
            for a in range(3):
                jac[:, idx, a] = np.cross(np.eye(3)[a], offset)
        jac[:, -1] = np.eye(3)[:, None, :]
        return jac

    jac = jacobian(base, fraction)
    contact = jacobian(anchors, marker_weights)
    if props:
        extra = np.zeros((n, len(factors), 3, 320 * len(props), 3), "f")
        for i, (_, pos, v) in enumerate(props):
            extra[:, len(names) + i, :, i * 320 : i * 320 + 320] = np.cross(
                np.eye(3)[None, :, None, :], v[:, None, :, :]
            )
        extra[:, -1] = np.eye(3)[:, None, :]
        jac = np.concatenate((jac, extra), axis=3)
        base = np.concatenate(
            [base] + [v + pos[:, None] for _, pos, v in props], axis=1
        )
    mat = jac.reshape(n, len(factors) * 3, -1)
    del jac
    toes = anchors[:, [1, 4]]
    supported = toes[:, :, 1] < np.min(toes[:, :, 1], axis=0) + 1.4
    supported &= np.roll(supported, -1, axis=0)
    if not loop:
        supported[-1] = False
    motion = travel(clip.name)
    reference = np.zeros_like(toes)
    if motion:
        reference = np.roll(toes, -1, axis=0) - toes
        distance = np.roll(np.array(clip.extras["frames"])[:, 1], -1)
        reference[:, :, [0, 2]] += distance[:, None, None] * np.array(motion)
        reference[:, :, 1] = 0
        reference *= np.minimum(
            1, 1.3 / np.maximum(np.linalg.norm(reference, axis=2, keepdims=True), 1e-8)
        )

    def objective(raw):
        x = raw.reshape(n, -1, 3)
        step = x * factors[None, :, None]
        disp = (step.reshape(n, 1, -1).astype("f") @ mat).reshape(base.shape)
        val, g = silhouette_loss(base + disp, weights, fields)
        grad = (mat @ g.reshape(n, -1, 1)).reshape(step.shape).astype(float)
        drift = np.einsum("nijkp,nij->nkp", contact, step)
        penalty = np.array([28, 40, 16] * 2)[None, :, None]
        val += 0.5 * np.sum(drift**2 * penalty)
        drift_grad = penalty * drift
        feet = drift[:, [1, 4]]
        residual = (np.roll(feet, -1, axis=0) - feet + reference) * supported[
            :, :, None
        ]
        val += 70 * np.sum(residual**2)
        drift_grad[:, [1, 4]] += 140 * (np.roll(residual, 1, axis=0) - residual)
        grad += np.einsum("nijkp,nkp->nij", contact, drift_grad)
        energy, reg = smooth(x, loop)
        val += 5 * np.sum(x * x) + 22 * energy
        grad = grad * factors[None, :, None] + 10 * x + 22 * reg
        return val, grad.ravel()

    initial = np.zeros(n * len(factors) * 3)
    solution = minimize(
        objective,
        initial,
        jac=True,
        method="L-BFGS-B",
        bounds=[(-1.25, 1.25)] * len(initial),
        options={"maxiter": 14, "ftol": 1e-6},
    )
    if not np.isfinite(solution.fun):
        raise ValueError(f"Invalid fit {bank}/{clip.name}")
    delta = solution.x.reshape(n, -1, 3) * factors[None, :, None]
    parent = {c: i for i, node in enumerate(actor.nodes) for c in node.children}
    for i, name in enumerate(names):
        axis = poses[:, parent[actor.names[name]], :3, :3]
        local = (
            np.linalg.solve(axis, delta[:, i, :, None])[:, :, 0]
            * np.linalg.norm(axis[:, :, 0], axis=1)[:, None]
        )
        key = (name, "rotation")
        tracks[key][:n] = (
            Rotation.from_rotvec(local) * Rotation.from_quat(original[key][:n])
        ).as_quat()
    root = poses[:, parent[actor.names["Hips"]], :3, :3]
    tracks["Hips", "translation"][:n] += np.linalg.solve(
        root, delta[:, -1, :, None] / px
    )[:, :, 0]
    for i, (name, _, _) in enumerate(props):
        key = (name, "rotation")
        tracks[key][:n] = (
            Rotation.from_rotvec(delta[:, len(names) + i])
            * Rotation.from_quat(original[key][:n])
        ).as_quat()
    for (name, kind), v in tracks.items():
        if (
            kind == "translation"
            and name != "Hips"
            and (name, "scale") in tracks
            and actor.names[name] in roots
        ):
            v[:n] += delta[:, -1] / px
