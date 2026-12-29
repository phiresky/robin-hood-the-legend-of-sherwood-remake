"""Estimate Marian's free cloak direction in each native sprite frame.

The calibrated camera renders 54 px per 1.68 m at 33 degrees. The 16 facings
share a single 3D solve and keep the original screen anchors. Only the drape
is fitted, leaving the skin, limbs and costume colours alone.
"""

import numpy as np
from marian_cloak_mesh import unit
from reconstruct_score import _reference
from scipy import ndimage
from scipy.spatial.transform import Rotation

PIN = np.array([0.0, 1.116, -0.065])
PIXELS_PER_METRE = 54 / 1.68
ORIGIN = np.array([0.0, 0.4])


def cameras(pitch=33.0):
    ang = (8 - np.arange(16)) * np.pi / 8
    c, s = np.cos(ang), np.sin(ang)
    a = np.deg2rad(pitch)
    return np.stack(
        (
            np.column_stack([c, np.zeros(16), s]),
            np.column_stack([-np.sin(a) * s, np.full(16, -np.cos(a)), np.sin(a) * c]),
        ),
        axis=1,
    )


PROJECTIONS = cameras()


def sphere(n):
    """Nearly uniform directions on the unit sphere, including inverted poses."""
    y = 2 * (np.arange(n) + 0.5) / n - 1
    s = np.sqrt(1 - y * y)
    a = np.arange(n) * np.pi * (3.0 - np.sqrt(5))
    return np.column_stack([s * np.sin(a), y, s * np.cos(a)])


def color_votes(key, k):
    """Reward velvet and foreground near the sample. Penalize the surrounding air."""
    targets = []
    support = []
    for i in range(16):
        rgb, ma, x, y = _reference("LadyMarian", key, i, k)
        r, g, b = rgb.astype(float).transpose(2, 0, 1)
        velvet = (r - g > 10) & (g < r * 0.71) & (b < 0.9 * r)
        dark = (b > g * 1.6) & (r > g * 1.4) & (b < 180)
        red = (velvet | dark) & ma
        region = np.pad(ma, 4)
        weight = np.pad(red.astype(float), 4)
        votes = ndimage.gaussian_filter(
            weight, 0.9
        ) * 0.54 + 0.46 * ndimage.gaussian_filter(region.astype(float), 1.25)
        votes -= 0.13 * ndimage.distance_transform_edt(~region).clip(0, 4)
        targets.append((votes, x - 4, y - 4))
        support.append(
            [np.argwhere(mask)[:, ::-1] + [x + 0.5, y + 0.5] for mask in (red, ma)]
        )
    return targets, support


def candidate(side, down):
    z = unit(np.cross(side, -down))
    x = unit(np.cross(-down, z))
    return np.stack([x, -down, z], axis=2)


def cape_estimate(pin, R, target, direction):
    # Evaluate the color support and silhouette near the mantle, back and hem.
    rots = candidate(R[:, 0], direction)
    refs = np.array(
        [
            [0, -0.886, -0.083],
            [0.224, -0.867, -0.030],
            [-0.224, -0.867, -0.030],
            [0, -0.48, -0.064],
            [0.178, -0.48, -0.020],
            [-0.178, -0.48, -0.020],
            [0, -0.987, -0.083],
        ]
    )
    coords = ((rots @ refs.T).transpose(0, 2, 1) + pin) * PIXELS_PER_METRE
    score = np.zeros(len(rots))
    for (votes, x, y), m in zip(target, PROJECTIONS):
        j = coords @ m.T
        pos = np.floor(j - [x, y] + ORIGIN).astype(int)
        col, row = pos.transpose(2, 0, 1)
        h, w = votes.shape
        own = (0 <= col) & (col < w) & (0 <= row) & (row < h)
        score += np.where(
            own, votes[row.clip(0, h - 1), col.clip(0, w - 1)], -0.62
        ).mean(1)
    score /= len(PROJECTIONS)
    score -= np.maximum(0, (direction @ R[:, 1]) + 0.15) ** 2 * 0.14
    score -= np.maximum(0, np.abs(direction @ R[:, 0]) - 0.53) ** 2 * 0.5
    score -= np.maximum(0, -coords[:, :, 1].min(1)) * 0.012
    return score


def points(a):
    """A compact convex support set on the outer cloak, in pin-local coordinates."""
    mask = (a.v[:, 2] < -0.02) & (a.v[:, 1] < 1.05) & (a.v[:, 1] > 0.075)
    mask |= (np.abs(a.v[:, 0]) > 0.27) & (a.v[:, 2] < 0.085) & (a.v[:, 1] < 0.90)
    mask &= (a.v[:, 2] < -0.092) | (np.abs(a.v[:, 0]) > 0.21)
    pos = a.v[mask] - PIN
    U = sphere(160)
    ids = np.unique((pos @ U.T).argmax(0))
    return pos[ids]


def support_rays(obs):
    """Project 12 image normals per facing back into world space."""
    angles = np.arange(12) * np.pi / 6
    U = np.column_stack([np.cos(angles), np.sin(angles)])
    rays = (U @ PROJECTIONS).reshape(-1, 3)

    def extent(q):
        if len(q) == 0:
            return np.full(len(U), -1e4)
        A = (q - ORIGIN) @ U.T
        n = min(len(q) - 1, round(0.003 * len(q)))
        return np.partition(A, -1 - n, axis=0)[-1 - n] + 0.47

    return (
        rays,
        np.vstack([extent(red) for red, ma in obs]).ravel(),
        np.vstack([extent(ma) for red, ma in obs]).ravel(),
    )


def optimize(orientation, pin, obs, base, verts):
    """Refine a rotation by the projected extrema with robust pixel residuals."""
    rays, red, alpha = support_rays(obs)
    R0 = Rotation.from_matrix(orientation)
    top = rays @ (pin * PIXELS_PER_METRE)
    shoulder = (
        top
        + np.linalg.norm(rays @ base[:, :2] * [0.21, 0.13], axis=1) * PIXELS_PER_METRE
        + np.maximum(0, (rays @ base[:, 1]) * 0.33 * PIXELS_PER_METRE)
    )
    w = R0
    for _ in range(8):
        pts = w.apply(verts) * PIXELS_PER_METRE
        proj = rays @ pts.T
        best = np.argmax(proj, 1)
        pred = proj[np.arange(len(proj)), best] + top
        want = np.minimum(red, alpha)
        red_weight = np.clip((want - shoulder) / 6.0, 0, 1)
        over = pred > alpha
        # Match the outer edge wherever red continues beyond the upper torso.
        diff = np.where(over, pred - alpha, pred - want)
        active = np.where(over, 1.65, red_weight * np.where(diff < 0, 1.0, 0.45))
        active *= np.clip((pred - top - 2) / 6, 0, 1)
        active *= np.minimum(1, 3 / np.maximum(np.abs(diff), 0.01))
        jac = np.cross(pts[best], rays)
        A = jac.T * active
        prior = (w * R0.inv()).as_rotvec()
        step = np.linalg.solve(
            A @ jac + np.eye(3) * 3050, A @ np.clip(diff, -8, 8) + prior * 2600
        )
        step /= max(1, np.linalg.norm(step) / 0.16)
        w = Rotation.from_rotvec(-step * 0.71) * w
    return w.as_matrix()


def fit(key, pins, spines, verts):
    """Use all views to associate the back and hem even when the actor rolls."""
    directions = sphere(865)
    result = []
    for k, (pin, spine) in enumerate(zip(pins, spines, strict=True)):
        votes, obs = color_votes(key, k)
        score = cape_estimate(pin, spine, votes, directions)
        # Exclude an undefined twist where drape and shoulders are parallel.
        score[np.abs(directions @ spine[:, 0]) > 0.985] = -np.inf
        good = np.maximum(0, score - score.max() + 0.048) ** 2
        down = unit(np.average(directions, axis=0, weights=good))
        rot = candidate(spine[:, 0], down[None, :])[0]
        if np.linalg.det(rot) < 0.99:
            raise ValueError(f"Indeterminate drape in action {key} frame {k}")
        result.append(optimize(rot, pin, obs, spine, verts))
    return np.array(result)
