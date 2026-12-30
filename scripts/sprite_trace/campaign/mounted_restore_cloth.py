"""Fit two cloth skirts over the rider's hip plates."""

import numpy as np
from scipy.ndimage import gaussian_filter
from scipy.spatial import cKDTree

from guard_restore_ik import unit
from mounted_restore_mount import surface_rgb


def center(y):
    return np.interp(
        y,
        [-0.25, -0.135, -0.087, -0.037, 0.018, 0.052],
        [0.086, 0.072, 0.062, 0.032, 0.006, 0.0],
    )


def cloth_side(a, sign, target, tone):
    # The upper row passes beneath the belt. The lower white edge tapers
    # to a short point on the outside of each thigh.
    grid = np.linspace(-1, 1, 55)
    along = np.r_[
        np.linspace(0, 0.829, 30),
        0.835,
        0.843,
        0.855,
        0.862,
        0.869,
        0.873,
        0.904,
        0.935,
        0.966,
        0.973,
        0.978,
        0.986,
        1.0,
    ]
    u, t = np.meshgrid(grid, along)
    hem = -0.210 + 0.058 * (np.sqrt((u - 0.17) ** 2 + 0.013) - 0.1) ** 1.25
    y = 0.043 + t * (hem - 0.043)
    angle = u * (1.60 - 0.04 * t)
    xx, yy, zz = a.v[target].T
    dx = sign * xx - center(yy)
    radial = np.sqrt(dx**2 + zz**2)
    loc = np.column_stack([yy, np.arctan2(zz, dx) * 0.088])
    query = np.column_stack([y.ravel(), angle.ravel() * 0.088])
    _, index = cKDTree(loc).query(query, k=20)
    radius = np.quantile(radial[index], 0.942, axis=1).reshape(u.shape)
    radius = (
        gaussian_filter(radius, (1.03, 1.0))
        + 0.0054
        + 0.0038 * np.clip(np.minimum(t * 9.0, (1.05 - t) * 3.0), 0.0, 1.0)
    )
    fold = 0.0021 * np.cos(19.0 * u + t * 0.61) + 0.0011 * np.sin(29.0 * u + t * 0.87)
    radius += fold * np.minimum(1.0, t * 4.0)
    vertices = np.stack(
        [sign * (center(y) + np.cos(angle) * radius), y, np.sin(angle) * radius],
        axis=-1,
    )
    n = sign * unit(
        np.cross(np.gradient(vertices, axis=1), np.gradient(vertices, axis=0))
    )
    s = np.arange(u.size).reshape(u.shape)
    quads = [s[:-1, :-1], s[:-1, 1:], s[1:, :-1], s[:-1, 1:], s[1:, 1:], s[1:, :-1]]
    faces = np.stack(quads, axis=-1).reshape(-1, 3)
    if sign < 0:
        faces = faces[:, ::-1]
    # The supporting skin follows the existing armor. Average over a few
    # neighbors to let the textile bridge tiny recesses in the plate.
    v = vertices.reshape(-1, 3)
    d, idx = cKDTree(a.v[target]).query(v, k=6)
    weight = 1.0 / np.maximum(d, 0.002) ** 2
    table = np.zeros((len(v), len(a.ids)))
    rows = np.arange(len(v))[:, None, None]
    np.add.at(table, (rows, a.j[target[idx]]), weight[:, :, None] * a.w[target[idx]])
    j = np.argsort(-table, axis=1)[:, :4]
    w = np.take_along_axis(table, j, axis=1)
    w /= w.sum(1, keepdims=True)
    grain = (
        0.836
        + 0.044 * np.cos(19 * u + 0.61 * t)
        + 0.019 * np.sin(29 * u + t * 0.87)
        + 0.04 * t
    )
    colors = grain[..., None] * tone
    colors[(abs(u) > 0.954) | (t > 0.832)] = [128.0, 81.0, 28.0]
    colors[(abs(u) > 0.995) | (t > 0.978)] = [79.0, 39.0, 17.0]
    colors[(t > 0.87) & (t < 0.975) & (abs(u) < 0.95)] = [213.0, 198.0, 173.0]
    colors[(t > 0.841) & (t < 0.858) & (abs(u) < 0.95)] = [197.0, 138.0, 69.0]
    return v, n.reshape(-1, 3), colors.reshape(-1, 3), j, w, faces


def panels(a):
    names = {a.nodes[node].name: i for i, node in enumerate(a.ids)}
    keys = ("Hips", "Spine02", "LeftUpLeg", "RightUpLeg")
    top = a.j[np.arange(len(a.v)), a.w.argmax(1)]
    active = np.isin(top, [names[k] for k in keys])
    x, y, z = a.v.T
    colors = surface_rgb(a)
    cloth = (
        (top < names["Hips"]) & (y > 0.75) & (y < 0.93) & (z < -0.09) & (abs(x) > 0.15)
    )
    tone = np.median(colors[cloth], axis=0)
    tone = np.clip(tone * [1.42, 1.54, 1.68], 0.0, 234.0)
    parts = []
    for sign in (-1, 1):
        chosen = np.flatnonzero(active & (sign * x > 0) & (y < 0.064) & (y > -0.24))
        v, n, c, j, w, f = cloth_side(a, sign, chosen, tone)
        parts.append([v, n, c, j, w, f + sum(len(b[0]) for b in parts)])
    return tuple(np.vstack(items) for items in zip(*parts, strict=True))
