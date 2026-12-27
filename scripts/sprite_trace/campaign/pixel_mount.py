"""Fit the combined knight/horse skin to the sixteen silhouettes at each sprite key."""

from functools import lru_cache

import numpy as np
from batches import height
from scipy.optimize import minimize
from scipy.sparse import coo_matrix
from scipy.spatial.transform import Rotation
from sequence_fit import masks, sample, silhouette_loss, smooth
from warhorse import LIMBS


@lru_cache(maxsize=1)
def surface(actor):
    """Collapse barycentric interpolation, skin weights and inverse binds once."""
    count = 6000
    tri, bary = sample(actor.v, actor.faces, np.random.default_rng(907), count)
    joints = actor.j[tri]
    nodes = np.asarray(actor.ids)[joints]
    coords = np.einsum("ntjik,ntk->ntji", actor.inv[joints], actor.coords[tri])
    coeff = coords * (bary[:, :, None] * actor.w[tri])[:, :, :, None]
    col = 4 * nodes[:, :, :, None] + np.arange(4)
    row = np.broadcast_to(np.arange(count)[:, None, None, None], col.shape)
    skin = coo_matrix(
        (coeff.ravel(), (row.ravel(), col.ravel())),
        shape=(count, 4 * len(actor.nodes)),
        dtype="f",
    ).tocsr()
    skin.eliminate_zeros()
    px = 1 / np.ptp(actor.skin(actor.transforms())[:, 1])
    return skin, np.full(count, 0.60, "f"), px


def forward(local, edges):
    world = local.copy()
    for parent, node in edges:
        world[:, node] = world[:, parent] @ local[:, node]
    return world


def pose_range(actor, world):
    # The hoof centre stays fixed throughout stance. Scale both joint
    # swings by clearance to avoid forcing a hoof through the floor.
    n = len(world)
    idx = actor.names
    limits = {}
    for limb in LIMBS:
        h = world[:, idx[limb + "Hoof"], 1, 3]
        clearance = np.clip((h - 0.008) / 0.18, 0, 1)
        limits[limb] = clearance[:, None] * [0.078, 0.034, 0.025]
        limits[limb + "Cannon"] = clearance[:, None] * [0.112, 0.03, 0.021]
    limits.update(
        Neck=[0.145, 0.097, 0.035],
        Poll=[0.125, 0.078, 0.035],
        Tail=[0.155, 0.095, 0.08],
        TailTip=[0.13, 0.08, 0.08],
    )
    # Once released the flail is parented to the hand only for storage.
    # Preserve world contact instead of dragging it along with the chest.
    held = (
        np.linalg.norm(
            world[:, idx["Handle"], :3, 3] - world[:, idx["RightHand"], :3, 3], axis=1
        )
        < 0.083
    )
    for name in ("Spine02", "RightArm", "RightForeArm", "LeftArm", "LeftForeArm"):
        limits[name] = held[:, None] * np.array([0.094, 0.12, 0.086])
    ids = [idx[name] for name in limits]
    return ids, np.stack([np.broadcast_to(v, (n, 3)) for v in limits.values()], axis=1)


def euler(angles):
    # Intrinsic XYZ. Each column of axes is the corresponding infinitesimal
    # angular velocity before transforming by the unmodified local rotation.
    x, y, _ = angles.transpose(2, 0, 1)
    axes = np.zeros((*angles.shape, 3))
    axes[:, :, 0, 0] = 1
    axes[:, :, 1, 1] = np.cos(x)
    axes[:, :, 2, 1] = np.sin(x)
    axes[:, :, 0, 2] = np.sin(y)
    axes[:, :, 1, 2] = -np.sin(x) * np.cos(y)
    axes[:, :, 2, 2] = np.cos(x) * np.cos(y)
    return Rotation.from_euler("XYZ", angles.reshape(-1, 3)).as_matrix().reshape(
        axes.shape
    ), axes


def hook(bank, clip, actor, tr, original):
    skin, weights, scale = surface(actor)
    px = height(bank) * scale
    target = masks(bank, clip)
    n = len(target)
    idx = actor.names
    edges = [(i, j) for i, node in enumerate(actor.nodes) for j in node.children]
    if any(i >= j for i, j in edges):
        raise ValueError("Expected topologically ordered mounted skin")
    rest = np.tile(np.eye(4), (n, len(actor.nodes), 1, 1))
    for j in actor.ids:
        name = actor.nodes[j].name
        rest[:, j, :3, 3] = original[name, "translation"][:n]
        rest[:, j, :3, :3] = Rotation.from_quat(
            original[name, "rotation"][:n]
        ).as_matrix()
    world = forward(rest, edges)
    nodes, limits = pose_range(actor, world)
    # Shift the saddle and horse together. Countertranslate at each leg
    # root so a standing foot cannot skate under the moving cloth.
    shift = np.zeros((n, len(actor.nodes), 3, 3))
    shift[:, idx["Barrel"]] = np.eye(3)
    inverse = world[:, idx["Barrel"], :3, :3].transpose(0, 2, 1)
    for name in LIMBS:
        shift[:, idx[name]] = -inverse
    fallen = np.clip((np.abs(rest[:, idx["Hips"], 0, 3]) - 0.10) / 0.32, 0, 1)
    shift[:, idx["Hips"]] = -inverse * fallen[:, None, None]
    shift *= np.array([0.98, 1.55, 1.65]) / px
    basis = rest[:, nodes, :3, :3]

    def apply(x):
        rot, axes = euler(x[:, :-1] * limits)
        local = rest.copy()
        local[:, nodes, :3, :3] = basis @ rot
        local[:, :, :3, 3] += np.einsum("njab,nb->nja", shift, x[:, -1])
        return local, forward(local, edges), axes

    def objective(raw):
        x = raw.reshape(n, -1, 3)
        local, mats, axes = apply(x)
        packed = mats[:, :, :3, :].transpose(1, 3, 0, 2).reshape(-1, n * 3).astype("f")
        points = (skin @ packed).reshape(-1, n, 3).transpose(1, 0, 2) * px
        val, g = silhouette_loss(points, weights, target)
        adjoint = skin.T @ g.transpose(1, 0, 2).reshape(-1, n * 3)
        grad = adjoint.reshape(-1, 4, n, 3).transpose(2, 0, 3, 1).astype(float) * px
        for parent, node in reversed(edges):
            grad[:, parent] += grad[:, node] @ local[:, node].transpose(0, 2, 1)
            grad[:, node] = mats[:, parent, :3, :3].transpose(0, 2, 1) @ grad[:, node]
        moment = grad[:, nodes, :, :3] @ local[:, nodes, :3, :3].transpose(0, 1, 3, 2)
        torque = (moment - moment.transpose(0, 1, 3, 2))[:, :, [2, 0, 1], [1, 2, 0]]
        dx = np.empty_like(x)
        dx[:, :-1] = np.einsum("njab,nja->njb", basis @ axes, torque) * limits
        dx[:, -1] = np.einsum("njab,nja->nb", shift, grad[:, :, :, 3])
        energy, reg = smooth(x, clip.extras["loop"])
        return val + 4 * np.sum(x * x) + 26 * energy, (dx + 8 * x + 26 * reg).ravel()

    x0 = np.zeros(n * (len(nodes) + 1) * 3)
    fit = minimize(
        objective,
        x0,
        jac=True,
        method="L-BFGS-B",
        bounds=[(-1.0, 1.0)] * len(x0),
        options={"maxiter": 11, "ftol": 2e-6},
    )
    if not np.isfinite(fit.fun):
        raise ValueError(f"{bank}/{clip.name}: invalid mounted fit")
    local, updated, _ = apply(fit.x.reshape(n, -1, 3))
    for j in nodes:
        tr[actor.nodes[j].name, "rotation"][:n] = Rotation.from_matrix(
            local[:, j, :3, :3]
        ).as_quat()
    for j in np.flatnonzero(shift.any(axis=(0, 2, 3))):
        tr[actor.nodes[j].name, "translation"][:n] = local[:, j, :3, 3]
    # Transport each end of the reins by the exact motion of the jaw
    # and glove. Preserve the existing release onto the saddle.
    for side in (-1, 1):

        def carry(bone, k, side=side):
            j = idx[bone]
            tip = world[:, idx[f"Rein{side}_{k}"], :3, 3]
            rel = np.einsum("nji,nj->ni", world[:, j, :3, :3], tip - world[:, j, :3, 3])
            return (
                updated[:, j, :3, 3]
                + np.einsum("nij,nj->ni", updated[:, j, :3, :3], rel)
                - tip
            )

        head = carry("Poll", 0)
        hand = carry("LeftHand", 5)
        body = carry("Barrel", 5)
        release = np.clip((np.abs(rest[:, idx["Hips"], 0, 3]) - 0.14) / 0.23, 0, 1)
        release = (release * release * (3 - 2 * release))[:, None]
        for k in range(6):
            offset = (1 - k / 5) * (head - body) + k / 5 * (hand - body) * (1 - release)
            tr[f"Rein{side}_{k}", "translation"][:n] += np.einsum(
                "nij,nj->ni", inverse, offset
            )
