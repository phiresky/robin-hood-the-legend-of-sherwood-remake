"""Fit independent finger and thumb motion on the restored soldier hand meshes."""

import numpy as np
import torch
from scipy.optimize import minimize
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components, dijkstra

from halberd_hands import frame
from soldier_restore_arms import dot, norm


def hand_bones(a, side):
    return [
        i
        for i, j in enumerate(a.ids)
        if a.nodes[j].name == side + "Hand" or a.nodes[j].name.startswith(side + "Curl")
    ]


def edges(faces):
    pairs = np.column_stack([faces.ravel(), np.roll(faces, 1, axis=1).ravel()])
    return np.unique(np.sort(pairs, axis=1), axis=0)


def components(v, graph):
    """Cut through the gap between the thumb and fingers distal to the web."""
    _, y, z = v.T
    distal = np.flatnonzero(y > 3.63)
    count, labels = connected_components(graph[distal][:, distal], directed=False)
    if count < 2:
        raise ValueError("Hand mesh has no separate thumb")
    finger = distal[labels == labels[np.argmax(y[distal])]]
    thumb = distal[labels == labels[np.argmax(z[distal])]]
    if np.isin(finger, thumb).any():
        raise ValueError("Unexpected thumb orientation")
    return finger, thumb


def mesh(a, side, px):
    """Weld UV seams temporarily so the solver cannot pull a seam apart."""
    bind = a.transforms()
    basis = frame(side) * np.array([1 if side == "Right" else -1, -1, 1])[None, :]
    h = a.names[side + "Hand"]
    active = (a.w * np.isin(a.j, hand_bones(a, side))).sum(1) > 0.55
    ids = np.flatnonzero(active)
    local = (a.skin(bind)[ids] - bind[h, :3, 3]) @ basis * px
    _, ix, inverse = np.unique(
        local.round(4), axis=0, return_index=True, return_inverse=True
    )
    split = inverse.ravel()
    faces = split[np.searchsorted(ids, a.faces[active[a.faces].all(1)])]
    v = local[ix]
    pairs = edges(faces)
    pairs = pairs[pairs[:, 0] != pairs[:, 1]]
    length = norm(v[pairs[:, 0]] - v[pairs[:, 1]])
    graph = coo_matrix((length, tuple(pairs.T)), shape=(len(v), len(v))).tocsr()
    finger, thumb = components(v, graph)
    if len(thumb) < 40 or len(finger) < 350 or length.min() <= 0:
        raise ValueError("Unexpected soldier hand topology")
    return ids, split, basis, (v, faces, pairs, length, graph, finger, thumb)


def smoothstep(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def weights(v, graph, finger, thumb):
    """Seed each knuckle by distance down the palm and surface paths to the thumb."""
    x, y, z = v.T
    df, dt = [
        dijkstra(graph, indices=u, directed=False, min_only=True).clip(max=20)
        for u in (finger, thumb)
    ]
    th = smoothstep(0.5 + (df - dt) / 1.9)
    th = np.maximum(th, smoothstep((x + 0.4) / 1.2) * smoothstep(z - 1.1))
    t = th * smoothstep((y - 0.9) / 1.8)
    yy = y - 0.11 * (z - 0.5) - np.mean(y[finger])
    c1 = (1 - th) * smoothstep((yy + 2.42) / 1.72)
    c2 = (1 - th) * smoothstep((yy + 0.6) / 1.32)
    c3 = (1 - th) * smoothstep((yy - 0.65) / 1.1)
    p = smoothstep((y - 0.85) / 2.15)
    root = 1 - c1 - t
    initial = np.column_stack([root * (1 - p), root * p, c1 - c2, c2 - c3, c3, t])

    # The fourth skinning slot remains available for the forearm. Allow a
    # neighboring joint to influence a vertex across up to two mesh edges.
    links = graph + graph.T
    prior = (
        initial
        + 0.19 * (links @ initial) / np.array(links.sum(1)).clip(0.001)
        + 0.035
        * (links @ (links @ initial))
        / np.array((links @ links).sum(1)).clip(0.001)
    )
    use = np.argsort(-prior, axis=1)[:, :3]
    choice = np.arange(len(v))[:, None], use
    fixed = np.zeros_like(initial)
    fixed[choice] = initial[choice]
    fixed /= fixed.sum(1, keepdims=True)
    active = np.where((prior[choice] > 1.0e-5) & (y[:, None] > 0.85))
    return fixed, active[0], use[active]


def seed(bank, side):
    """Supply three finger pivots and an opposing thumb pivot in native units."""
    layout = np.array(
        [[-1.27, 3.62, -44], [-1.12, 5.1, -43], [-0.65, 6.1, -14], [0.16, 1.35, -35.0]]
    )
    if bank == "Soldier B":
        layout[:3, 1] += 0.22
    if side == "Left":
        layout[:, 0] -= 0.2
    layout[:, 2] = np.radians(layout[:, 2])
    return np.r_[
        layout.ravel(),
        0.12,
        -0.36,
        -0.57 if bank == "Soldier B" and side == "Left" else -0.03,
    ]


def bounded(loss, x, bounds, iterations):
    result = minimize(
        loss,
        x,
        method="L-BFGS-B",
        jac=True,
        bounds=bounds,
        options={"maxiter": iterations},
    )
    if result.status not in (0, 1) or not np.isfinite(result.fun):
        raise ValueError(f"Failed to fit hand: {result.message}")
    return result.x


def optimize(bank, side, v, faces, pairs, length, graph, finger, thumb):
    """First fit joint pivots and angles. Then allow local weight corrections."""

    def tensor(x):
        return torch.as_tensor(x, dtype=torch.double)

    def sq(x):
        return (x * x).sum()

    seed_values = tensor(seed(bank, side))
    factors = tensor(
        [
            0.22,
            0.21,
            0.23,
            0.22,
            0.21,
            0.22,
            0.21,
            0.2,
            0.26,
            0.26,
            0.34,
            0.23,
            0.13,
            0.2,
            0.16,
        ]
    )
    vec = tensor(v)
    initial = tensor(length)
    center = tensor([0.32, 3.2])
    idx = np.flatnonzero(v[:, 1] > 2)
    outer = 1.68 if bank == "Soldier B" else 1.62
    radius = 0.495 if bank == "Soldier A" and side == "Left" else 0.625
    tip = finger[v[finger, 1] > np.percentile(v[finger, 1], 90)]
    tri = faces[np.all(v[faces, 1] > 0.6, axis=1)]
    normal = np.cross(v[tri[:, 1]] - v[tri[:, 0]], v[tri[:, 2]] - v[tri[:, 0]])
    area = norm(normal)
    good = area > 0.003
    tri = tri[good]
    reference = tensor(normal[good] / area[good, None] ** 2)
    goal = tensor([1.36, 3.21])
    fixed, row, col = weights(v, graph, finger, thumb)
    source = tensor(fixed)
    start, end = pairs.T

    def compute(x):
        values = seed_values + factors * x[:15]
        w = source.clone()
        if len(x) > 15:
            w[row, col] += x[15:] * 0.21
            w = w / w.sum(1, keepdim=True)
        q = values[:12].reshape(4, 3)
        c, s = torch.cos(q[:, 2]), torch.sin(q[:, 2])
        rot = torch.stack((c, s, -s, c), dim=1).reshape(4, 2, 2)
        result = [vec, vec]
        for k in range(4):
            xy = vec[:, :2]
            for j in ([3] if k == 3 else range(k, -1, -1)):
                xy = (xy - q[j, :2]) @ rot[j] + q[j, :2]
            result.append(torch.cat((xy, vec[:, 2:]), dim=1))
        u = (w.T[:, :, None] * torch.stack(result)).sum(0) + (1 - w[:, :1]) * values[
            12:
        ]
        angle = torch.cat([tensor([0, 0]), torch.cumsum(q[:3, 2], 0), q[3:, 2]])
        return u, w, angle, values

    def loss(z):
        x = tensor(z).requires_grad_()
        u, w, angle, _ = compute(x)
        radial = torch.linalg.vector_norm(u[:, :2] - center, dim=1)
        cost = 3 * sq(x[:15]) + 60 * sq(u[tip, :2].mean(0) - goal)
        cost += 300 * sq(torch.relu(radius + 0.03 - radial[idx]))
        cost += 4 * sq(torch.relu(radial[finger] - outer))
        cost += 18 * sq(torch.relu(radial[tip] - 1.29))
        cost += 9 * sq(torch.relu(radial[thumb] - 1.56))
        cost += 3 * sq(torch.relu(u[thumb, 1] - 4.25))
        cost += 11 * sq(torch.relu(0.95 - u[thumb, 0]))
        cost += sq(torch.relu(1.12 - u[tip, 0]))
        cost += 3 * sq(radial[finger].mean() - (radius + 0.49))
        if side == "Left" and bank == "Soldier B":
            # Leave clearance below the greatsword crossguard.
            cost += 10 * sq(torch.relu(u[idx, 2] - 2.47))
        strain = abs(torch.linalg.vector_norm(u[start] - u[end], dim=1) / initial - 1)
        cost += (
            0.9 * sq(strain) + 85 * sq(torch.relu(strain - 0.26)) + 0.27 * sq(x[15:])
        )

        # Compare oriented area with the expected rotation. This catches
        # triangles that fold back even when their edges stay short.
        pts = u[tri]
        normal = torch.cross(pts[:, 1] - pts[:, 0], pts[:, 2] - pts[:, 0], dim=1)
        a = (w @ angle)[tri].mean(1)
        xx, yy, zz = reference.T
        expected = torch.stack(
            [xx * a.cos() - yy * a.sin(), xx * a.sin() + yy * a.cos(), zz], dim=1
        )
        cost += 34 * sq(torch.relu(0.51 - (normal * expected).sum(1)))
        cost.backward()
        return float(cost.detach()), x.grad.numpy()

    bounds = [(-2.2, 2.2)] * 15
    setup = bounded(loss, np.zeros(15), bounds, 220)
    bounds.extend(zip(-fixed[row, col] * 0.94 / 0.21, np.ones(len(row))))
    fit = bounded(loss, np.r_[setup, np.zeros(len(row))], bounds, 220)
    u, w, _, params = compute(tensor(fit))
    strain = norm(u.numpy()[start] - u.numpy()[end]) / length
    if np.max(abs(strain - 1)) > 0.5 or w.min() < 0:
        raise ValueError(f"{bank} {side} grip exceeded hand strain or weight limits")
    return w.numpy(), params.numpy()


def adjust(a, arm, fore, ids, change):
    """Change the cuff share without altering the ratios of the hand weights."""
    old = fore[ids, None]
    new = (old + change[:, None]).clip(0.001, 0.999)
    wt = a.w[ids] * np.where(a.j[ids] == arm, new / old, (1 - new) / (1 - old))
    a.w[ids] = wt / wt.sum(1, keepdims=True)


def settle(a, side, w, arm):
    """Limit residual compression under the less common wrist rotations."""
    fore = (a.w * (a.j == arm)).sum(1)
    hand = (a.w * np.isin(a.j, hand_bones(a, side))).sum(1)
    pairs = edges(a.faces[(hand[a.faces] > 0.65).all(1)])
    pairs = pairs[(fore[pairs] > 0.003).any(1)]
    rest = a.skin(a.transforms())
    length = norm(rest[pairs[:, 0]] - rest[pairs[:, 1]])
    use, index = np.unique(pairs[length > 0.0005], return_inverse=True)
    i, j = index.reshape(-1, 2).T

    # Skin only the wrist strip for every saved key. Replace its forearm
    # weight by one to get the derivative of each vertex position.
    bones, slot = np.unique(a.j[use], return_inverse=True)
    weights = np.zeros((len(use), len(bones), 4))
    np.add.at(
        weights,
        (np.arange(len(use))[:, None], slot.reshape(a.j[use].shape)),
        a.w[use, :, None] * a.coords[use, None, :],
    )
    motion = (w[:, np.asarray(a.ids)[bones]] @ a.inv[bones])[:, :, :3]
    posed = (
        weights.reshape(len(use), -1)
        @ motion.transpose(1, 3, 0, 2).reshape(len(bones) * 4, -1)
    ).reshape(len(use), len(w), 3)
    straight = (
        a.coords[use] @ motion[:, np.searchsorted(bones, arm)].transpose(0, 2, 1)
    ).transpose(1, 0, 2)
    shift = (straight - posed) / (1 - fore[use, None, None])
    shift[fore[use] <= 0.003] = 0
    _, slot = np.unique(a.v[use].round(5), axis=0, return_inverse=True)
    slot = slot.ravel()
    length = length[length > 0.0005, None, None]
    delta = (posed[i] - posed[j]) / length
    gap = abs(norm(delta) - 1)
    if gap.max() < 0.48:
        return
    u, v = shift[i] / length, shift[j] / length
    # Exclude edges which cannot enter the penalty under the allowed
    # changes to the two endpoints. Keep UV seam copies together.
    bound = 0.026
    rows, keys = np.nonzero(gap + bound * (norm(u) + norm(v)) > 0.465)
    u, v, delta = u[rows, keys], v[rows, keys], delta[rows, keys]
    p, q = slot[i[rows]], slot[j[rows]]

    def loss(x):
        vec = delta + u * x[p, None] - v * x[q, None]
        d = norm(vec).clip(1.0e-7)
        err = d - 1
        e = np.sign(err) * np.maximum(abs(err) - 0.465, 0)
        g = (e / d)[:, None] * vec
        grad = np.bincount(p, dot(g, u), minlength=len(x)) - np.bincount(
            q, dot(g, v), minlength=len(x)
        )
        return 0.45 * x @ x + e @ e, 0.9 * x + 2 * grad

    count = slot.max() + 1
    change = bounded(loss, np.zeros(count), [(-bound, bound)] * count, 100)
    valid = fore[use] > 0.003
    adjust(a, arm, fore, use[valid], change[slot[valid]])


def cuff(a, side, w):
    """Balance the existing forearm weights over representative wrist rotations."""
    hand, elbow, finger = [a.names[side + k] for k in ("Hand", "ForeArm", "Curl1")]
    fore_joint = a.ids.index(elbow)
    fw = (a.w * (a.j == fore_joint)).sum(1)
    hw = (a.w * np.isin(a.j, hand_bones(a, side))).sum(1)
    valid = (fw > 0.003) & (hw > 0.08) & (hw + fw > 0.99999)
    pairs = edges(a.faces[valid[a.faces].any(1)])
    use, indices = np.unique(pairs, return_inverse=True)
    ij = indices.reshape(-1, 2)
    _, vs, inverse = np.unique(
        a.v[use].round(5), axis=0, return_index=True, return_inverse=True
    )
    inv = inverse.ravel()
    ok = valid[use[vs]]
    rest = a.skin(a.transforms())[use]
    length = norm(rest[ij[:, 0]] - rest[ij[:, 1]])
    ix, iy = ij[length > 0.0005].T
    length = length[length > 0.0005][None, :, None]

    # Sample diverse angles and both open and closed hands.
    features = np.concatenate(
        [
            np.linalg.solve(w[:, elbow, :3, :3], w[:, k, :3, :3]).reshape(len(w), 9)
            for k in (hand, finger)
        ],
        axis=1,
    )
    keys = [0]
    dist = np.full(len(features), np.inf)
    for _ in range(83):
        dist = np.minimum(dist, np.sum((features - features[keys[-1]]) ** 2, axis=1))
        keys.append(int(np.argmax(dist)))
    poses = (w[keys][:, a.ids] @ a.inv)[:, :, :3]
    init = np.einsum("nvijk,vi,vk->nvj", poses[:, a.j[use]], a.w[use], a.coords[use])
    fore = a.coords[use] @ poses[:, fore_joint].transpose(0, 2, 1)
    delta = (fore - init) / (1 - fw[use, None]).clip(0.03)
    delta[:, ~valid[use]] = 0
    # Squared normalized length of each deformed edge is a quadratic
    # in the weight changes at its two endpoints.
    u = delta[:, ix] / length
    v = delta[:, iy] / length
    c = (init[:, ix] - init[:, iy]) / length
    i, j = inv[ix], inv[iy]
    uu, uv, vv = dot(u, u), 2 * dot(u, v), dot(v, v)
    uc, vc, cc = 2 * dot(u, c), 2 * dot(v, c), dot(c, c)

    def loss(x):
        t = np.zeros(len(vs))
        t[ok] = x
        p, q = t[i], t[j]
        ratio = np.sqrt(
            (cc + p * (uc + uu * p - uv * q) + q * (vv * q - vc)).clip(1.0e-10)
        )
        gap = ratio - 1
        extra = np.sign(gap) * np.maximum(abs(gap) - 0.30, 0)
        rare = np.sign(gap) * np.maximum(abs(gap) - 0.392, 0)
        cost = np.sum(gap**2 + 24 * extra**2 + 5200 * rare**2) / len(keys)
        dx = (gap + 24 * extra + 5200 * rare) / ratio / len(keys)
        grad = np.bincount(
            i, (dx * (uc + 2 * uu * p - uv * q)).sum(0), minlength=len(vs)
        )
        grad += np.bincount(
            j, (dx * (2 * vv * q - vc - uv * p)).sum(0), minlength=len(vs)
        )
        return cost + 10 * x @ x, grad[ok] + 20 * x

    base = fw[use[vs]][ok]
    bounds = list(
        zip(np.maximum(-base + 0.001, -0.15), np.minimum(1 - base - 0.001, 0.15))
    )
    change = np.zeros(len(vs))
    change[ok] = bounded(loss, np.zeros(len(base)), bounds, 170)
    ids = use[valid[use]]
    adjust(a, fore_joint, fw, ids, change[inv[valid[use]]])
    settle(a, side, w, fore_joint)
