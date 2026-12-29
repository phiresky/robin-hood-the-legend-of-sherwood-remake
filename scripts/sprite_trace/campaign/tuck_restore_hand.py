"""Fit Tuck's thumb and fingers to the mace without moving any bind-pose vertices."""

import numpy as np
import torch
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial.transform import Rotation

from soldier_restore_arms import norm
from soldier_restore_skin import bounded, edges, smoothstep

# All measurements are in sprite pixels in the undisturbed bind pose.
# The expanded robe moved the cuffs outwards but left the old wrist pivots.
SIDES = ("Right", "Left")
PIVOTS = np.array([[-18.3, 25.9, 6.0], [18.3, 25.86, 5.57]])
CENTER = np.array([-17.96, 24.02, 6.65])
BASIS = Rotation.from_euler("x", -8, degrees=True).as_matrix()


def surface(a, scale):
    """Weld UV seams temporarily. Skin all copies of a vertex together."""
    points = a.skin(a.transforms()) * scale
    _, ix, inverse = np.unique(
        points.round(4), axis=0, return_inverse=True, return_index=True
    )
    split = inverse.ravel()
    v = points[ix]
    faces = split[a.faces]
    pairs = edges(faces)
    pairs = pairs[pairs[:, 0] != pairs[:, 1]]
    length = norm(v[pairs[:, 0]] - v[pairs[:, 1]])
    graph = coo_matrix((length, tuple(pairs.T)), shape=(len(v), len(v))).tocsr()
    return v, split, faces, graph


def groups(graph, mask):
    which = np.flatnonzero(mask)
    _, labels = connected_components(graph[which][:, which], directed=False)
    sizes = np.bincount(labels)
    return [which[labels == i] for i in np.argsort(-sizes) if sizes[i] >= 6]


def patch(surface, side):
    """Trace the exposed palm by connectivity to exclude the wide bell sleeve."""
    v, split, faces, graph = surface
    x, y, z = v.T
    if side == "Left":
        x, z = -x, z + 0.42
    near = (x < -16.36) & (z > 3.85) & (y < 26.65) & (y > 20)
    patches = groups(graph, near)
    if not patches or len(patches[0]) != (572 if side == "Right" else 587):
        raise ValueError(f"Unexpected {side} hand topology")
    ids = patches[0]
    region = faces[np.isin(faces, ids).all(1)]
    f = np.searchsorted(ids, region)
    sub = graph[ids][:, ids]
    distance = dijkstra(graph, indices=ids[y[ids] < 25], min_only=True, directed=False)
    return v[ids], f, sub, ids, distance[split]


def weights(xyz, sub):
    """Initial smooth weights across three knuckles and the thumb web."""
    finger, thumb = groups(sub, xyz[:, 1] < 23.88)
    if xyz[thumb, 0].mean() <= xyz[finger, 0].mean() + 1:
        raise ValueError("Expected separate fingers and thumb")
    v = (xyz - CENTER) @ BASIS
    x, y, z = v.T
    df, dt = [
        dijkstra(sub, indices=u, min_only=True, directed=False) for u in (finger, thumb)
    ]
    th = smoothstep(0.5 + (df - dt) / 1.4)
    th = np.maximum(th, smoothstep((x + 0.4) / 0.9) * smoothstep(z + 0.22))
    t = th * smoothstep((1.62 - y) / 1.13)
    f1 = (1 - th) * smoothstep((1.12 - y) / 1.65)
    f2 = (1 - th) * smoothstep((0.04 - y) / 1.3)
    f3 = (1 - th) * smoothstep((-0.97 - y) / 1.25)
    w = np.column_stack([1 - t - f1, f1 - f2, f2 - f3, f3, t])
    return v, w, finger, thumb


def solve(v, w, finger, thumb, f, sub):
    """Fit a cylinder inside the grasp, limiting edge strain and triangle folds."""
    seed = np.array(
        [[-1.21, 0.17, 46], [-1.20, -0.94, 50], [-1.19, -1.87, 43], [-0.13, 0.97, 43.0]]
    )
    seed[:, 2] = np.radians(seed[:, 2])

    def t(x):
        return torch.as_tensor(x, dtype=torch.double)

    def sq(x):
        return (x * x).sum()

    pairs = edges(f)
    p, q = pairs.T
    length = t(norm(v[p] - v[q]))
    before = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    keep = norm(before) > 0.005
    f = f[keep]
    before = before[keep]
    N = t(before / norm(before)[:, None] ** 2)
    seedx = t(seed)
    V = t(v)
    source = t(w)
    tau = t([0.11, 0.16, 0.13])
    links = sub + sub.T
    # A neighboring joint may influence a vertex without exceeding four slots.
    possible = w + 0.09 * (links @ w) / np.asarray(links.sum(1)).clip(0.001)
    use = np.argsort(-possible, axis=1)[:, :4]
    rows, col = np.where(
        (np.take_along_axis(possible, use, 1) > 1.0e-6) & (v[:, 1, None] < 1.7)
    )
    cols = use[rows, col]
    tip = finger[v[finger, 1] < -1.78]
    keep = thumb[v[thumb, 1] < 0.04]

    def compute(x, frac):
        values = seedx + tau * x[:12].reshape(4, 3)
        weights = source.clone()
        if len(x) > 12:
            weights[rows, cols] += x[12:] * 0.21
            weights = weights / weights.sum(1, keepdim=True)
        c, s = torch.cos(frac * values[:, 2]), torch.sin(frac * values[:, 2])
        rot = torch.stack((c, s, -s, c), dim=1).reshape(4, 2, 2)
        parts = [V[:, :2]]
        for k in range(4):
            xy = V[:, :2]
            for j in ([3] if k == 3 else range(k, -1, -1)):
                xy = (xy - values[j, :2]) @ rot[j] + values[j, :2]
            parts.append(xy)
        xy = (weights.T[:, :, None] * torch.stack(parts)).sum(0)
        u = torch.cat((xy, V[:, 2:]), dim=1)
        angle = torch.cat([t([0]), torch.cumsum(values[:3, 2], 0), values[3:, 2]])
        return u, weights, angle, values

    def loss(z):
        x = t(z).requires_grad_()
        u, weights, angle, _ = compute(x, 1)
        radial = torch.linalg.vector_norm(u[:, :2], dim=1)
        cost = 2.2 * sq(x[:12]) + 1.0 * sq(x[12:])
        # Check edge and face interiors as well as vertices against the handle.
        cost += 1300 * sq(torch.relu(0.619 - radial))
        center = torch.linalg.vector_norm(u[f, :2].mean(1), dim=1)
        cost += 1100 * sq(torch.relu(0.597 - center))
        middle = torch.linalg.vector_norm(0.5 * (u[p, :2] + u[q, :2]), dim=1)
        cost += 800 * sq(torch.relu(0.594 - middle))
        cost += 5 * sq(torch.relu(radial[finger] - 1.51))
        cost += 6 * sq(torch.relu(radial[thumb] - 1.52))
        cost += 34 * sq(u[tip, :2].mean(0) - t([0.95, -0.47]))
        cost += 11 * sq(torch.relu(0.42 - u[tip, 0]))
        cost += 25 * sq(torch.relu(0.12 - u[keep, 1]))
        cost += 16 * sq(u[thumb, :2].mean(0) - t([1.13, 0.37]))
        cost += 25 * sq(torch.relu(u[tip, 1] + 0.09))
        cost += 1 * sq(radial[finger].mean() - 1.07)
        for frac, k in [(1, 1), (0.54, 0.24)]:
            if frac < 1:
                u, *_ = compute(x, frac)
            norm = torch.linalg.vector_norm(u[p] - u[q], dim=1) / length
            gap = abs(norm - 1)
            cost += k * (
                0.22 * sq(gap)
                + 9 * sq(torch.relu(gap - 0.23))
                + 100 * sq(torch.relu(gap - 0.4))
            )
            n = torch.cross(u[f[:, 1]] - u[f[:, 0]], u[f[:, 2]] - u[f[:, 0]], dim=1)
            ang = (weights[f].mean(1) @ angle) * frac
            c, s = torch.cos(ang), torch.sin(ang)
            X, Y, Z = N.unbind(1)
            target = torch.stack((X * c - Y * s, X * s + Y * c, Z), dim=1)
            cost += k * 12 * sq(torch.relu(0.53 - (n * target).sum(1)))
        cost.backward()
        return cost.item(), x.grad.numpy()

    bounds = [(-2.8, 2.8)] * 12
    x = bounded(loss, np.zeros(12), bounds, 90)
    bounds += [(-min(1.0, val / 0.21), 1.0) for val in w[rows, cols]]
    x = bounded(loss, np.r_[x, np.zeros(len(cols))], bounds, 180)
    _, weights, _, values = compute(t(x), 1)
    return values.numpy(), weights.numpy()
