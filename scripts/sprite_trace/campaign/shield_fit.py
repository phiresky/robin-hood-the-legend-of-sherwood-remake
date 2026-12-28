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


def parry_travel(pivot, rotation):
    """Bound both material endpoints across the five-key overhead parry."""
    if len(pivot) != 5:
        raise ValueError("Unexpected shield parry timing")
    ends = np.array([[0, -14.27, 1.92], [0, 12.41, 1.87]]) - GRIP
    arms = ends @ rotation.transpose(0, 2, 1)
    points = arms + pivot[:, None]
    delta = np.diff(points, axis=0)
    distance = np.linalg.norm(delta, axis=-1, keepdims=True).clip(1e-8)
    # Travel per interval in native pixels, including the two-tick swing.
    excess = (distance - np.array([25, 5, 57, 31])[:, None, None]).clip(0)
    gradient = 76 * excess * delta / distance
    forces = np.zeros_like(points)
    forces[:-1] -= gradient
    forces[1:] += gradient
    return 38 * np.sum(excess**2), forces.sum(1), np.cross(arms, forces).sum(1)


def fit(bank, c, a, tr, gpu, *, combat=False, separate=False):
    if not bank.startswith("Soldier A") or (
        not combat and not c.name.startswith("BeingLifted")
    ):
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
    if combat:
        names = ("LeftArm", "Head", "Spine02")
        radii = [1, 2.7, 3]
    else:
        names = ("LeftArm", "Head", "LeftForeArm", "LeftHand")
        radii = [0.5, 2.6, 0.9, 0.4]
    joints = w[:, [a.names[name] for name in names]][:, :, :3, 3] * px
    if separate:
        target = "RightHand" if c.name == "GettingFreeFromWasp" else "Sword"
        right = w[:, a.names[target], :3, 3] * px

    # A ten-pixel lever gives angles and translations comparable step sizes.
    def loss(x):
        x = x.reshape(n, 6)
        y = x[:, 3:] / 10
        R = Rotation.from_rotvec(y).as_matrix() @ r0
        arm = (v - center) @ R.transpose(0, 2, 1)
        pts[:, -len(v) :] = arm + (pivot + x[:, :3])[:, None]
        e, g = gpu(pts, weights, images)
        g = g[:, -len(v) :].astype(float)
        pos = pivot + x[:, :3]
        cost, shift, moment = clearance(pos, R[:, :, 2], joints, radii)
        e += cost
        tau = np.cross(arm, g).sum(1) + moment
        if separate:
            sep = pos - right
            length = np.linalg.norm(sep, axis=1).clip(1e-8)
            overlap = np.minimum(0, length - 7.5)
            e += 100 * np.sum(overlap**2)
            # Separation acts at the pivot, so it contributes no torque.
            g[:, 0] += (200 * overlap / length)[:, None] * sep
        if c.name == "ParryingShield":
            travel, force, torque = parry_travel(pos, R)
            e += travel
            tau += torque
            g[:, 0] += force
        gy = rotation_gradient(y, tau)
        prior = np.array([0.55] * 3 + [0.034] * 3)
        return (
            e + np.sum(x * x * prior),
            (np.column_stack([g.sum(1) + shift, gy / 10]) + 2 * x * prior).ravel(),
        )

    x = np.zeros(n * 6)
    if c.name == "ParryingShield":
        # Seed the face-on final poses, where an edge-on start is ambiguous.
        x[-12:] = [4, -10, 0, 2, 9, 3, 4, -4, 4, -9, -2, -1]
    if separate:
        x.reshape(-1, 6)[:, :3] += r0[:, :, 2] * 4
    # The rasterizer accumulates in float32. Avoid line searches below its precision.
    res = minimize(
        loss,
        x,
        method="L-BFGS-B",
        jac=True,
        options=(
            {"maxiter": 80} if combat else {"maxiter": 80, "maxls": 45, "ftol": 1e-6}
        ),
    )
    if res.status == 2:
        # A failed float32 line search returns the previous iterate. Rescore
        # that pose directly against both the seed and the unmodified board.
        score, grad = loss(res.x)
        limit = min(loss(x)[0], loss(np.zeros_like(x))[0])
        if not (np.isfinite(grad).all() and np.isfinite(score) and score < limit):
            raise ValueError(f"{bank}/{c.name} shield fit stalled at {score}")
        print(bank, c.name, "line search stopped after improvement", limit, score)
    elif res.status not in (0, 1) or not np.isfinite(res.fun):
        raise ValueError(f"{bank}/{c.name} shield fit failed {res.message}")
    z = res.x.reshape(n, 6)
    R = Rotation.from_rotvec(z[:, 3:] / 10).as_matrix() @ r0
    tr["Shield", "rotation"][:n] = Rotation.from_matrix(R).as_quat()
    tr["Shield", "translation"][:n] = (pivot + z[:, :3] - R @ center) / px
