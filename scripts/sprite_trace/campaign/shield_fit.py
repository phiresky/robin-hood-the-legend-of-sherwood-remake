"""Align the rigid heater shield in all sprite views around the hand grip."""

import numpy as np
from scipy.optimize import minimize
from scipy.spatial.transform import Rotation

from batches import height, reference_height
from pixel_pose import COUNT, _attachments, _linearize, _surface, _world, sample
from sequence_fit import masks

# In native pixels, behind the convex board.
GRIP = np.array([-2.0, 2.0, -1.6])


def rotation_gradient(y, tau):
    """Apply the transposed SO(3) left Jacobian to world-space torque."""
    u = np.linalg.norm(y, axis=1, keepdims=True).clip(1e-6)
    return (
        tau
        - (1 - np.cos(u)) / u**2 * np.cross(y, tau)
        + (u - np.sin(u)) / u**3 * np.cross(y, np.cross(y, tau))
    )


def clearance(positions, normal, joints, radii):
    """Keep joints behind the board. Return loss, force and torque gradients."""
    relative = joints - positions[:, None]
    penetration = np.maximum(0, (relative * normal[:, None]).sum(-1) + radii)
    gradient = 80 * penetration[:, :, None] * normal[:, None]
    return (
        40 * np.sum(penetration**2),
        -gradient.sum(1),
        np.cross(gradient, relative).sum(1),
    )


def fit(bank, c, a, tr, gpu):
    if not bank.startswith("Soldier A") or not c.name.startswith("BeingLifted"):
        raise ValueError(f"Unexpected shield fit {bank}/{c.name}")
    n = len(c.extras["frames"])
    px = height(bank) / reference_height(a.a.asset.extras, np.ptp(a.v[:, 1]))
    lut, props = _surface(a)
    w = _world(a, tr, n)
    base, _, pos, _ = _linearize(a, w, ["Hips"], px, lut)
    clouds, *_ = _attachments(a, w, tr, props, px, pos)
    clouds.pop("Shield")
    prim = a.a.meshes[a.nodes[a.names["Shield"]].mesh].primitives[0]
    verts = a.get(prim.attributes.POSITION)
    ids, bc = sample(
        verts, a.get(prim.indices).reshape(-1, 3), np.random.default_rng(7441), 700
    )
    # Use enough samples to cover the broad face and the narrow outer edge.
    v = np.einsum("ij,ijk->ik", bc, verts[ids]) * px
    pts = np.concatenate([base, *clouds.values(), np.zeros((n, len(v), 3))], 1).astype(
        "f"
    )
    weights = np.full(pts.shape[1], 0.26, "f")
    weights[:COUNT] = 0.68
    weights[-len(v) :] = 0.4
    images = masks(bank, c)
    if images.shape[-1] % 4:
        images = np.pad(images, ((0, 0), (0, 0), (1, 1), (1, 1)))
    r0 = Rotation.from_quat(tr["Shield", "rotation"][:n]).as_matrix()
    if not np.allclose(tr["Shield", "scale"][:n], 1):
        raise ValueError(f"{c.name} needs a visible unit-scale shield")
    center = GRIP
    pivot = tr["Shield", "translation"][:n] * px + r0 @ center
    names = ("LeftArm", "Head", "LeftForeArm", "LeftHand")
    joints = w[:, [a.names[name] for name in names]][:, :, :3, 3] * px

    # A ten-pixel lever gives angles and translations comparable step sizes.
    def loss(x):
        x = x.reshape(n, 6)
        y = x[:, 3:] / 10
        R = Rotation.from_rotvec(y).as_matrix() @ r0
        arm = (v - center) @ R.transpose(0, 2, 1)
        pts[:, -len(v) :] = arm + (pivot + x[:, :3])[:, None]
        e, g = gpu(pts, weights, images)
        g = g[:, -len(v) :].astype(float)
        cost, shift, moment = clearance(
            pivot + x[:, :3], R[:, :, 2], joints, [0.5, 2.6, 0.9, 0.4]
        )
        tau = np.cross(arm, g).sum(1) + moment
        gy = rotation_gradient(y, tau)
        prior = np.array([0.55] * 3 + [0.034] * 3)
        return (
            e + cost + np.sum(x * x * prior),
            (np.column_stack([g.sum(1) + shift, gy / 10]) + 2 * x * prior).ravel(),
        )

    x = np.zeros(n * 6)
    # The rasterizer accumulates in float32. Avoid line searches below its precision.
    res = minimize(
        loss,
        x,
        method="L-BFGS-B",
        jac=True,
        options={"maxiter": 80, "maxls": 45, "ftol": 1e-6},
    )
    z = res.x.reshape(n, 6)
    if res.status not in (0, 1) or not np.isfinite(res.fun):
        raise ValueError(f"{bank}/{c.name} shield fit failed {res.message}")
    R = Rotation.from_rotvec(z[:, 3:] / 10).as_matrix() @ r0
    tr["Shield", "rotation"][:n] = Rotation.from_matrix(R).as_quat()
    tr["Shield", "translation"][:n] = (pivot + z[:, :3] - R @ center) / px
