"""Fit each officer's scabbard to the moving belt and keep the sword seated.

Work in native sprite pixels so clearances are consistent between skins. The
case is angled against sampled body geometry and the floor at each pose.
"""

import numpy as np
from scipy import sparse
from scipy.ndimage import gaussian_filter1d
from scipy.spatial.transform import Rotation

from reconstruct_sheath import _mesh
from reconstruct_sheath_mesh import _LEATHER, _PATINA, _Mesh


def sampler_body(a, px):
    """Cache the sparse skinning map for a voxel sample around the left hip."""
    v = a.v * px
    x, y, z = v.T
    valid = (y <= 37.0) & (x > -7.0) & ((abs(x) < 9.75) | (y < 24.0)) & (z > -4.55)
    if "RightCapeFootPanel" in a.names:
        # exclude cape by skin and geometry, include wide skirt
        candidates = [i for i, n in enumerate(a.ids) if "Cape" in a.nodes[n].name]
        valid &= (a.w * np.isin(a.j, candidates)).sum(1) < 0.45
    ids = np.flatnonzero(valid)
    ids = ids[np.unique((v[ids] / 0.9).round(), axis=0, return_index=True)[1]]
    graph = sparse.coo_matrix(
        (
            (a.coords[ids, None, :] * a.w[ids, :, None]).ravel(),
            (
                np.repeat(np.arange(len(ids)), 16),
                (
                    4 * a.j[ids, :, None].astype(int) + np.arange(4)[None, None, :]
                ).ravel(),
            ),
        ),
        shape=(len(ids), len(a.ids) * 4),
    ).tocsr()

    def sample(w):
        s = w[:, a.ids] @ a.inv
        return (
            graph @ s[:, :, :3].transpose(1, 3, 0, 2).reshape(len(a.ids) * 4, -1)
        ).reshape(len(ids), len(w), 3).transpose(1, 0, 2) * px

    return sample


def draw_index(act):
    """Map the two reverse transitions and the shorter charging draw to one clock."""
    if act == "TransitionRaisingSword":
        return np.arange(8)
    if act == "TransitionLoweringSword":
        return np.arange(7, -1, -1)
    if act == "TransitionCharging":
        return np.array([0, 0, 0, 0, 1, 3, 4, 5, 6, 7])


def guard_seat(c):
    """Hilt distance along the case axis in native pixels, zero once released."""
    name = c["name"]
    n = len(c["extras"]["frames"])
    step = draw_index(name)
    if step is not None:
        return np.array([3.62, 3.62, 3.62, 6.0, 9.0, 0.0, 0.0, 0.0])[step]
    held = "Sword" in name or "Smalltalk" in name or name in ("Provoking", "Menacing")
    return np.full(n, 0.0 if held else 3.62)


def mount(a, px, c, w, sample):
    """Search the belt for the closest viable hanger angle and horizontal offset.

    The sheath hangs from the actor's left side. For each pitch and outward
    slope, solve directly for the smallest offset that clears the sampled
    body. Blending near ties avoids jitter when a moving thigh is tangent.
    """
    H = a.names["Hips"]
    hip = w[:, H] @ np.linalg.inv(a.transforms()[H])
    anchor = hip[:, :3, 3] * px
    R = hip[:, :3, :3]
    cape = "RightCapeFootPanel" in a.names
    v = sample(w)
    x, y, z = ((v - anchor[:, None]) @ R).transpose(2, 0, 1)
    floor = np.minimum(0.0, v[:, :, 1].min(1))
    u = np.array([7.85 if cape else 7.45, 33.45, 4.2])
    theta = 0.305 if cape else 0.734
    active = guard_seat(c)
    level = np.append(active, active[0 if c["extras"]["loop"] else -1])
    slopes = np.array([-0.02, 0.06, 0.14, 0.22, 0.30, 0.40, 0.52, 0.65, 0.82])
    allcost = []
    lines = []
    base_y = anchor[:, 1] + (R @ u)[:, 1]
    tests = [theta - 0.16, theta, theta + 0.16, theta + 0.32, theta + 0.56]
    if (base_y - floor < 26.0).any():
        tests.extend(
            [theta + 0.85, theta + 1.10, theta - 0.42, theta - 0.72, theta - 1.10]
        )
    for angle in tests:
        co, si = np.cos(angle), np.sin(angle)
        d = (u[1] - y) * co + (u[2] - z) * si
        e = (u[1] - y) * si - (u[2] - z) * co
        shaft = (d >= -0.25) & (d < 25.0) & (abs(e) <= 1.58)
        guard = (d > -1.45) & (d < 1.2) & (abs(e) < 3.65) & (level[:, None] > 0.1)
        hilt = (d > -8.6) & (d < 1.6) & (abs(e) < 0.9) & (level[:, None] > 0.1)
        radius = np.where(
            shaft, 1.01 * np.sqrt((1.0 - (e / 1.58) ** 2).clip(0, 1)) + 0.15, -200.0
        )
        radius = np.where(guard, np.maximum(0.85, radius), radius)
        radius = np.where(hilt, np.maximum(0.77, radius), radius)
        for slope in slopes:
            needed = (x + radius - d * slope).max(1)
            outward = np.maximum(u[0], needed).clip(max=10.4)
            axis = np.array([-slope, co, si]) / np.sqrt(1.0 + slope * slope)
            P = (
                anchor
                + R[:, :, 0] * outward[:, None]
                + R[:, :, 1] * u[1]
                + R[:, :, 2] * u[2]
            )
            tip = P - (R @ axis) * 24.84
            loss = (
                4.0 * (outward - u[0]) ** 2
                + 12.0 * (needed - outward).clip(0.0) ** 2
                + 65.0 * (slope - 0.20) ** 2
                + 88.0 * (angle - theta) ** 2
                + 10.0 * (floor + 0.55 - tip[:, 1]).clip(0.0) ** 2
            )
            allcost.append(loss)
            lines.append(
                np.column_stack([outward, np.tile([slope, angle], (len(w), 1))])
            )
    loss = np.stack(allcost)
    prob = np.exp(-(loss - loss.min(0)) / 1.85)
    xx, dx, theta = np.sum(prob[:, :, None] * np.stack(lines), 0).T / prob.sum(0)
    # Preserve belt attachment and damp isolated changes to the case angle.
    loop = c["extras"]["loop"]

    def filtered(value, width):
        x = gaussian_filter1d(value[:-1], width, mode="wrap" if loop else "nearest")
        return np.r_[x, x[0 if loop else -1]]

    theta = filtered(theta, 0.7)
    dx = np.maximum(dx - 0.06, filtered(dx, 0.9))
    xx = np.maximum(xx - 0.24, filtered(xx, 0.85))
    # Keep the tip above the local ground when the officer rolls onto his back.
    for _ in range(4):
        co = np.cos(theta)
        si = np.sin(theta)
        tilt = np.sqrt(1.0 + dx * dx)
        start_y = anchor[:, 1] + R[:, 1, 0] * xx + R[:, 1, 1] * u[1] + R[:, 1, 2] * u[2]
        tip_y = (
            start_y
            - 24.84 * (R[:, 1, 1] * co + R[:, 1, 2] * si - R[:, 1, 0] * dx) / tilt
        )
        miss = (floor + 0.3 - tip_y).clip(0.0)
        gradient = 24.84 * (R[:, 1, 1] * si - R[:, 1, 2] * co) / tilt
        theta += (miss * gradient / (gradient * gradient + 4.0)).clip(-0.25, 0.25)
    # The left hand turns the case forward before the right hand pulls the
    # blade out. This also keeps the guard and knuckles clear of the chest.
    draw = draw_index(c["name"])
    forward = np.zeros(len(w))
    if draw is not None and cape:
        strength = np.array([0.0, 0.42, 0.84, 0.96, 1.0, 1.0, 0.44, 0.0])[draw]
        strength = np.r_[strength, strength[-1]]
        theta = theta + (np.maximum(theta, 0.76) - theta) * strength
        xx = np.maximum(xx, 7.85 + 0.9 * strength)
        dx = dx + (0.26 - dx) * strength
        forward = 1.45 * strength
    co = np.cos(theta)
    si = np.sin(theta)
    # Smoothing a safe angle can put the point back inside the thigh.
    # Reproject only the lower blade out past the deformed greaves.
    drop = u[1] - y
    gap = u[2] + forward[:, None] - z
    depth = drop * co[:, None] + gap * si[:, None]
    width = drop * si[:, None] - gap * co[:, None]
    near = (depth > 1.0) & (depth < 25.0) & (abs(width) < 1.54)
    radius = 1.14 * np.sqrt(np.maximum(0.0, 1.0 - (width / 1.54) ** 2)) + 0.28
    required = np.where(near, x + radius, -200.0)
    slope = ((required - xx[:, None]) / np.maximum(3.0, depth)).max(axis=1)
    dx = np.maximum(dx, np.minimum(slope, 0.7))
    xx = np.maximum(xx, np.minimum(10.55, (required - depth * dx[:, None]).max(axis=1)))
    V = np.column_stack([-dx, co, si]) / np.sqrt(1.0 + dx[:, None] ** 2)
    U = np.column_stack([np.zeros(len(w)), si, -co])
    Q = R @ np.stack([U, V, np.cross(U, V)], axis=2)
    start = (
        anchor
        + R[:, :, 0] * xx[:, None]
        + R[:, :, 1] * u[1]
        + R[:, :, 2] * (u[2] + forward)[:, None]
    )
    return start, Q, level


def apply_mount(a, px, c, tr, w, sample):
    if ("Scabbard", "rotation") not in tr:
        return
    start, Q, level = mount(a, px, c, w, sample)
    visible = level > 0.01
    tr["Scabbard", "translation"] = start / px
    tr["Scabbard", "rotation"] = Rotation.from_matrix(Q).as_quat()
    if ("Sword", "rotation") in tr:
        rot = Q @ np.diag([-1.0, -1.0, 1.0])
        tp = tr["Sword", "translation"].copy()
        qt = tr["Sword", "rotation"].copy()
        scale = tr["Sword", "scale"].copy()
        scale[visible, :] = np.where((scale[visible, 1] > 0.1)[:, None], 1.0, 0.0)
        tp[visible] = (start + Q[:, :, 1] * level[:, None])[visible] / px
        qt[visible] = Rotation.from_matrix(rot[visible]).as_quat()
        tr["Sword", "translation"] = tp
        tr["Sword", "rotation"] = qt
        tr["Sword", "scale"] = scale


def sling(a, d, data, px):
    """Fold a dark leather hanger behind the case throat and into the belt."""
    g = a.a.meshes[a.nodes[a.names["Scabbard"]].mesh].primitives[0]
    v, n, c, f = [
        a.get(i)
        for i in [
            g.attributes.POSITION,
            g.attributes.NORMAL,
            g.attributes.COLOR_0,
            g.indices,
        ]
    ]
    mesh = _Mesh()
    rings = [
        (0.0, -1.76, -0.55, 0.97, 0.56),
        (0.27, -1.7, -1.16, 0.94, 0.55),
        (0.78, -0.94, -2.14, 0.91, 0.5),
        (1.2, -0.55, -3.0, 0.98, 0.49),
        (1.48, 0.06, -4.75, 1.14, 0.53),
        (1.51, 0.21, -5.43, 1.13, 0.53),
    ]
    trims = []
    for x, y, z, w, h in rings:
        sides = np.arange(12) * np.pi / 6.0
        u, vv = np.cos(sides), np.sin(sides)
        trims.append(
            np.column_stack(
                [
                    x + w * np.sign(u) * np.abs(u) ** 0.46,
                    y + h * np.sign(vv) * np.abs(vv) ** 0.55,
                    np.full(len(u), z),
                ]
            )
        )
    for j in range(len(trims) - 1):
        for i in range(len(sides)):
            prev = trims[j]
            nxt = trims[j + 1]
            color = _PATINA if j == 0 else _LEATHER if i % 3 else (0.043, 0.017, 0.007)
            mesh.face([prev[i - 1], nxt[i - 1], nxt[i], prev[i]], color)
    mesh.face(trims[0], _LEATHER)
    mesh.face(trims[-1][::-1], _LEATHER)
    p, m, t, k = mesh.build(1.0 / px)
    _mesh(
        d,
        data,
        a,
        "Scabbard",
        (
            np.vstack([v, p]),
            np.vstack([n, m]),
            np.vstack([c, t]),
            np.r_[f.ravel(), k + len(v)].astype(f.dtype),
        ),
    )


def rotation(m):
    return m[..., :3, :3] / np.linalg.norm(m[..., :3, :3], axis=-2, keepdims=True)


def schedule(clip, tr):
    """Right hand closure at native keys, including the partial approach."""
    scale = tr.get(("Sword", "scale"))
    n = len(clip["extras"]["frames"])
    if scale is None:
        return np.zeros(n)
    step = draw_index(clip["name"])
    grip = (
        (guard_seat(clip) == 0.0).astype(float)
        if step is None
        else np.array([0.0, 0.13, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0])[step]
    )
    if clip["name"] == "BeingUnconsciousSword":
        return grip
    return grip * (scale[:-1, 1] > 0.1)
