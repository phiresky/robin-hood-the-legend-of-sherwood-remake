"""Fit the two officer hands around the existing sword hilt without editing geometry.

The palm frames are mirrored so that both thumbs oppose the fingers. Calibration
uses native pixel units. The first three pivots carry the fingers, the remaining
two the thumb. No joint angle is applied by default in the bind pose.
"""

from functools import lru_cache

import numpy as np

from forest_body import patch
from guard_restore_hand import Layout, Rig, influences, palm_frame, thumb_weight

SIDES = ("Right", "Left")

# Initial estimates per hand. Entries are five distances below the wrist,
# five offsets across the palm, five bend angles, and the grip centre.
INITIAL = {
    "cloak_Right": [
        3.03,
        5.42894429,
        5.84,
        2.52,
        4.71,
        -1.68071342,
        -0.87110919,
        -0.90301636,
        -0.178494,
        1.221506,
        0.25,
        0.5420487,
        0.68039076,
        0.5409669,
        -0.09,
        0.53663998,
        -4.4,
    ],
    "cloak_Left": [
        3.03,
        5.07291912,
        5.84,
        2.52,
        4.55982375,
        -2.00386513,
        -1.21514248,
        -1.38541518,
        -0.55181179,
        0.84818821,
        0.25,
        0.52362929,
        0.65797297,
        0.58850094,
        -0.09,
        0.25697107,
        -4.4,
    ],
    "armor_Right": [
        3.51963154,
        4.82274659,
        5.84,
        2.52,
        4.71,
        -0.42425738,
        -1.33713247,
        -1.05999854,
        0.17264967,
        0.5981182,
        0.25,
        0.62379195,
        0.69227737,
        0.45170091,
        -0.87830951,
        0.32787105,
        -4.38992764,
    ],
    "armor_Left": [
        3.03,
        5.05892771,
        5.84,
        2.52,
        4.71,
        -0.69298752,
        -1.52752848,
        -1.2554132,
        -0.14345862,
        0.28025053,
        0.25,
        0.71067512,
        0.65905705,
        0.5148338,
        -0.78520543,
        0.12791622,
        -4.32983585,
    ],
}


def region(a, side, px):
    """Weld UV duplicates for the solver while preserving original skin indices."""
    b = a.transforms()
    H = a.names[side + "Hand"]
    ij = a.ids.index(H)
    fw = (a.w * (a.j == ij)).sum(1)
    xyz = a.skin(b)
    v = (xyz - b[H, :3, 3]) @ palm_frame(side) * px
    w = (fw > 0.2) & (v[:, 1] < 0.15)
    t = a.faces[w[a.faces].all(1)]
    idx = np.unique(t)
    p, mapping = np.unique(v[idx].round(5), axis=0, return_inverse=True)
    f = mapping.ravel()[np.searchsorted(idx, t)]

    return idx, mapping.ravel(), p, f


class Region:
    def __init__(self, p, f):
        self.f = f
        e = np.unique(
            np.sort(np.stack([f.ravel(), np.roll(f, 1, 1).ravel()], 1), axis=1), axis=0
        )
        d = np.linalg.norm(p[e[:, 0]] - p[e[:, 1]], axis=1)
        self.e = e[d > 0.02]
        self.d = d[d > 0.02]
        self.v = p
        self.thumb_scale = 3.64 / 4.15
        self.thumb = thumb_weight(p * [1, self.thumb_scale, 1], f) > 0.5
        self.tm = (self.thumb) & (p[:, 1] < -4.1)
        self.fm = (~self.thumb) & (p[:, 1] < -3.85)
        self.fx = np.mean(p[self.fm, 0])
        self.z = np.mean(p[self.fm, 2])
        self.dt = p[:, 1].min()

    def layout(self, x):
        centers = np.array([3.65, 5.25, 6.39, 2.29, 4.29])
        widths = np.array([2.0, 1.04, 0.94, 1.96, 1.2])
        return Layout(
            list(zip(x[5:10], -x[:5], x[10:15])),
            centers,
            widths,
            np.r_[x[15:], self.z],
            self.thumb_scale,
        )


def calibrate(reg, x0):
    """Fit five knuckle pivots and an opposing grip with elastic surface constraints."""
    import torch

    from soldier_restore_skin import bounded

    def t(v):
        return torch.as_tensor(v, dtype=torch.double)

    def sq(x):
        return (x * x).sum()

    seed = t(x0)
    prior = t([0.28] * 5 + [0.3] * 5 + [0.2] * 5 + [0.24, 0.27])
    init = influences(reg.layout(x0), reg.v, reg.f)
    v = t(reg.v)
    y = reg.v[:, 1]
    contacts = reg.f[(y[reg.f] < -1.6).all(1)]
    candidates = [reg.e[(y[reg.e] < -1.6).all(1)], contacts]
    p, q = reg.e.T
    d = t(reg.d)
    focus = np.flatnonzero(y < -1.5)
    tip = np.flatnonzero((~reg.thumb) & (y < reg.dt + 0.85))
    fingers = np.flatnonzero(reg.fm)
    thumb = np.flatnonzero(reg.tm)
    under = np.flatnonzero(reg.fm & (y < -5.0) & (y > -6.2))
    n = np.cross(
        reg.v[contacts[:, 1]] - reg.v[contacts[:, 0]],
        reg.v[contacts[:, 2]] - reg.v[contacts[:, 0]],
    )
    h = np.linalg.norm(n, axis=1)
    valid = h > 0.015
    normal = t(n[valid] / h[valid, None] ** 2)
    surf = contacts[valid]
    # allow only adjacent phalanx to carry the knuckle
    prev = init.copy() * 0
    np.add.at(prev, p, init[q])
    np.add.at(prev, q, init[p])
    span = init + 0.07 * prev
    best = np.argsort(-span, axis=1)[:, :3]
    active = np.where(
        (span[np.arange(len(v))[:, None], best] > 1e-5) & (y[:, None] < -1.4)
    )
    row, col = active[0], best[active]
    hard = np.zeros_like(init)
    hard[row, col] = 1
    init = np.where(y[:, None] < -1.4, init * hard, init)
    init /= init.sum(1, keepdims=True)
    weights = t(init)

    def compute(z, r):
        a = seed + prior * z[:17]
        w = weights.clone()
        if len(z) > 17:
            w[row, col] += z[17:] * 0.20
            w = w / w.sum(1, keepdim=True)
        bends = a[10:15] * r
        centers = torch.stack([a[5:10], -a[:5]], 1)
        co = bends.cos()
        si = bends.sin()
        R = torch.stack([co, si, -si, co], 1).view(5, 2, 2)
        pts = [v[:, :2]]
        for k in range(5):
            xy = v[:, :2]
            for j in range(k, 2 if k > 2 else -1, -1):
                xy = (xy - centers[j]) @ R[j] + centers[j]
            pts.append(xy)
        turn = torch.cat(
            [t([0.0]), torch.cumsum(bends[:3], 0), torch.cumsum(bends[3:], 0)]
        )
        r = torch.stack(pts)
        posed = torch.cat([(w.T[:, :, None] * r).sum(0), v[:, 2:]], 1)
        return a, w, turn, posed

    def cost(raw):
        z = t(raw).requires_grad_()
        a, w, turn, u = compute(z, 1.0)
        center = a[15:17]
        radial = torch.linalg.vector_norm(u[:, :2] - center, dim=1)
        loss = 1.5 * sq(z[:17]) + 94 * sq(
            u[tip, :2].mean(0) - center - t([1.13, -0.05])
        )
        loss += 3 * sq(center - t([reg.fx + 1.49, -4.05]))
        loss += 1500 * sq(torch.relu(0.745 - radial[focus]))
        for tri in candidates:
            dist = torch.linalg.vector_norm(u[tri, :2].mean(1) - center, dim=1)
            loss += 480 * sq(torch.relu(0.726 - dist))
        loss += 2 * sq(torch.relu(radial[fingers] - 1.71)) + 4 * sq(
            torch.relu(radial[thumb] - 1.6)
        )
        loss += 3 * sq(torch.relu(0.95 - (u[tip, 0] - center[0]))) + 6 * sq(
            torch.relu(0.86 - (u[thumb, 0] - center[0]))
        )
        loss += 2 * sq(torch.relu(0.86 - (center[1] - u[under, 1])))
        loss += 8 * sq(radial[fingers].mean() - 1.18) + 18 * sq(
            radial[thumb].mean() - 1.12
        )
        loss += 6 * sq(torch.relu(1.95 - turn[3]))
        for r in [1.0, 0.52]:
            if r != 1.0:
                a, w, turn, u = compute(z, r)
            stretch = abs(torch.linalg.vector_norm(u[p] - u[q], dim=1) / d - 1)
            loss += (
                0.6 * sq(stretch)
                + 75 * sq(torch.relu(stretch - 0.27))
                + 480 * sq(torch.relu(stretch - 0.405))
            )
            tri = u[surf]
            pose = torch.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0], dim=1)
            twist = (w @ turn)[surf].mean(1)
            xx, yy, zz = normal.T
            expect = torch.stack(
                [
                    xx * twist.cos() - yy * twist.sin(),
                    xx * twist.sin() + yy * twist.cos(),
                    zz,
                ],
                1,
            )
            loss += 38 * sq(torch.relu(0.48 - (pose * expect).sum(1)))
        loss += 0.17 * sq(z[17:])
        loss.backward()
        return float(loss.detach()), z.grad.numpy()

    bounds = [(-1.6, 1.6)] * 10 + [
        (-0.88, 2.0),
        (-1.8, 1.75),
        (-1.58, 2.0),
        (-1.45, 1.92),
        (-1.78, 1.8),
        (-1.9, 1.9),
        (-1.6, 1.75),
    ]
    a = bounded(cost, np.zeros(17), bounds, 100)
    bounds.extend(zip(-init[row, col] * 0.93 / 0.20, np.ones(len(row))))
    b = bounded(cost, np.r_[a, np.zeros(len(row))], bounds, 235)
    result, w, _turn, posed = compute(t(b), 1.0)
    h = posed.numpy()
    min_radius = np.linalg.norm(h[:, :2] - result.numpy()[15:], axis=1).min()
    maximum_strain = np.abs(np.linalg.norm(h[p] - h[q], axis=1) / reg.d - 1).max()
    if min_radius < 0.69 or maximum_strain > 0.46:
        raise ValueError(
            f"Officer hand calibration outside grip bounds ({min_radius=:0.3f}, {maximum_strain=:0.3f})"
        )
    return w.numpy(), result.numpy()


@lru_cache(maxsize=4)
def solution(key, points, faces):
    """Palette variants share calibration only when the exact welded hand matches."""
    reg = Region(
        np.frombuffer(points, "<f8").reshape(-1, 3).copy(),
        np.frombuffer(faces, "<i8").reshape(-1, 3).copy(),
    )
    w, x = calibrate(reg, np.array(INITIAL[key]))
    return w, x, reg.z


def rig(a, d, data, n, px):
    """Append ten finger joints and two grasp markers while retaining the bind mesh."""
    bind = a.transforms()
    joints = a.j.copy()
    weights = a.w.copy()
    skin = d["skins"][0]
    skin["joints"] = list(a.ids)
    inv = list(a.inv)
    nodes = d["nodes"]
    hands = {}
    for side in SIDES:
        idx, mapping, points, faces = region(a, side, px)
        key = ("cloak" if n.startswith("Officer") else "armor") + "_" + side
        fw, x, z = solution(
            key, points.astype("<f8").tobytes(), faces.astype("<i8").tobytes()
        )
        hand = a.names[side + "Hand"]
        wrist = bind[hand]
        basis = palm_frame(side)
        local = np.linalg.solve(wrist[:3, :3], basis)
        unit = local / np.linalg.norm(local, axis=0)
        grasp = np.r_[x[15:17], z]
        sign = 1 if side == "Right" else -1
        ids = [a.ids.index(hand)]
        bends = []
        for i in range(5):
            if i in (0, 3):
                parent = hand
                previous = np.zeros(3)
            key = side + ("Curl" + str(i + 1) if i < 3 else "CurlThumb" + str(i - 2))
            y = np.r_[x[5 + i], -x[i], 0.0]
            node = len(nodes)
            nodes.append(
                {"name": key, "translation": (local @ (y - previous) / px).tolist()}
            )
            nodes[parent].setdefault("children", []).append(node)
            root = wrist.copy()
            root[:3, 3] += basis @ y / px
            inv.append(np.linalg.solve(root, wrist @ a.inv[ids[0]]))
            ids.append(len(inv) - 1)
            skin["joints"].append(node)
            bends.append((node, unit[:, 2] * x[10 + i] * sign))
            previous = y
            parent = node
        mark = local @ grasp / px
        nodes[hand].setdefault("children", []).append(len(nodes))
        nodes.append({"name": side + "Grasp", "translation": mark.tolist()})
        hands[side] = Rig(bends, unit @ grasp, mark, unit[:, 2])
        fw = fw[mapping]
        existing = joints[idx] == ids[0]
        total = (existing * weights[idx]).sum(1)
        w = np.column_stack([weights[idx] * ~existing, fw * total[:, None]])
        j = np.column_stack([joints[idx], np.tile(ids, (len(idx), 1))])
        top = np.argsort(-w, axis=1)[:, :4]
        assigned = np.take_along_axis(w, top, axis=1)
        joints[idx] = np.where(assigned > 0, np.take_along_axis(j, top, axis=1), 0)
        weights[idx] = assigned / assigned.sum(1, keepdims=True)
    attr = d["meshes"][0]["primitives"][0]["attributes"]
    for name, val in [("WEIGHTS_0", weights), ("JOINTS_0", joints)]:
        patch(a, d, data, attr[name], val)
    acc = d["accessors"][skin["inverseBindMatrices"]]
    matrices = np.asarray(inv, dtype="<f4").transpose(0, 2, 1)
    acc["count"] = len(inv)
    d["bufferViews"][acc["bufferView"]] = {
        "buffer": 0,
        "byteOffset": len(data),
        "byteLength": matrices.nbytes,
    }
    data.extend(matrices.tobytes())
    return hands
