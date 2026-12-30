"""Separate the officers' fused sleeves and let the mantle drape from the back.

The four colour variants share the same UV layout and topology. Use the intact
orange cloak as a cutting pattern, retaining every original triangle, material
and UV seam. Distances below are measured at native sprite scale. The solver
only replaces the seven old cloth tracks and the costume skin weights.
"""

from pathlib import Path
from types import SimpleNamespace

import numpy as np
from scipy import sparse
from scipy.sparse.csgraph import connected_components, maximum_flow
from scipy.spatial.transform import Rotation

from carryfit import subset
from leg_posture import leg_tracks
from marian_cloak_mesh import check_closed, frame, paired_edges, sleeve, trails
from repair_cast import append_track, save, validate
from restore_body import compile_views
from stock_playback import world_matrices


def panel(a, px):
    """Find the mantle by a colour and geometry cut on welded triangle adjacency."""
    u, _, m = np.unique(a.v, axis=0, return_inverse=True, return_index=True)
    m = m.ravel()
    F = m[a.faces]
    P = u[F] * px
    xyz = P.mean(1)
    x, y, z = xyz.T
    X = abs(x)
    color = np.asarray(a.pic)
    i, j = (a.uv * np.array(a.pic.size)).astype(int).T
    v = color[j.clip(0, color.shape[0] - 1), i.clip(0, color.shape[1] - 1), :3].astype(
        float
    )
    r, g, b = v[a.faces].mean(1).T
    pigment = np.clip((0.46 * r - 0.45 * g - b) / 18.0, -1.0, 1.0)
    lower = np.maximum(-z - 3.0, np.minimum(X - 9.77, 3.0 - z))
    middle = np.maximum(-z - 5.50, np.minimum(X - 6.92, -z - 0.95))
    upper = np.maximum(-z - 4.63, np.minimum(X - 7.3, -z - 1.11))
    ramp = np.clip((y - 18.0) / 10, 0.0, 1.0)
    mid = np.clip((y - 33.0) / 6.0, 0.0, 1.0)
    guess = lower * (1.0 - ramp) + ramp * (middle * (1.0 - mid) + upper * mid)
    bias = np.clip(guess, -1.0, 1.0) * 0.95 + 0.69 * pigment
    bias = np.minimum(np.clip(bias, -1.0, 1.0), np.clip((45.0 - y) / 1.35, -1.0, 1.0))
    area = np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 1]), axis=1) * 0.5
    edges, (s, t) = paired_edges(F, len(u))
    size = np.linalg.norm(u[edges[:, 1]] - u[edges[:, 0]], axis=1) * px
    cost = np.rint(
        2000 * size * np.clip(1.0 - 0.52 * abs(pigment[s] - pigment[t]), 0.18, 1.0)
    ).astype(int)
    sw = np.rint(2000 * area * bias).astype(int)
    n = len(F)
    graph = sparse.coo_matrix(
        (
            np.r_[cost, cost, sw.clip(0), (-sw).clip(0)],
            (
                np.r_[s, t, np.full(n, n), np.arange(n)],
                np.r_[t, s, np.arange(n), np.full(n, n + 1)],
            ),
        ),
        shape=(n + 2,) * 2,
    ).tocsr()
    residual = graph - maximum_flow(graph, n, n + 1).flow
    cut = np.zeros(n + 2, bool)
    cut[sparse.csgraph.breadth_first_order(residual, n, return_predecessors=False)] = 1
    cut = cut[:n].copy()
    for value in [True, False]:
        ids = (cut[s] == value) & (cut[t] == value)
        g = sparse.coo_matrix(
            (np.ones(ids.sum()), (s[ids], t[ids])), shape=(n, n)
        ).tocsr()
        _, C = connected_components(g, directed=False)
        count = np.bincount(C[cut == value])
        cut[(cut == value) & (C != count.argmax())] = not value
    mark = cut[s] != cut[t]
    border = np.where(cut[s, None], edges, edges[:, ::-1])[mark]

    return u * px, cut, border


def pattern(source, px):
    """Recover the intact body topology once for the full set of colour variants."""
    template, _ = subset(source, ())
    if len(template.v) != 38829 or len(template.faces) != 57992:
        raise ValueError("Expected the intact Officer02 body")
    return template.v, template.uv, template.faces, panel(template, px)


def underarms(u, border):
    """Find the two closed sleeve cuts extending below the shoulder seam."""
    lo = np.asarray(max(trails(border), key=len))
    for side in (-1, 1):
        p = np.roll(
            lo, -np.argmin(u[lo, 1] + np.where(side * u[lo, 0] > 6.0, 0.0, 20.0)) + 32
        )
        i = np.where(u[p[:33], 1] >= 43)[0][-1]
        j = np.where(u[p[33:], 1] >= 43)[0][0] + 33
        yield p[i : j + 1]


def divide(a, d, px, reference):
    """Duplicate only the seam vertices, then close each side of both darts."""
    v, uv, faces, (u, cut, border) = reference
    if not np.array_equal(a.v, v) or not np.array_equal(a.uv, uv):
        raise ValueError("Cloak pattern requires matching positions and UVs")
    f = faces.copy().astype(int)
    p = d["meshes"][0]["primitives"][0]
    attrs = {k: a.get(i).copy() for k, i in p["attributes"].items()}
    cape = np.zeros(len(a.v), bool)
    cape[f[cut]] = True
    common = cape.copy()
    cape[f[~cut]] = False
    ids = np.flatnonzero(common & ~cape)
    index = np.arange(len(a.v))
    index[ids] = len(a.v) + np.arange(len(ids))
    f[cut] = index[f[cut]]
    cape = np.r_[cape, np.ones(len(ids), bool)]
    for k, t in attrs.items():
        attrs[k] = np.concatenate([t, t[ids]])
    arms = np.zeros(len(cape), bool)
    for darts in underarms(u, border):
        for coat, pos, tri, uv in sleeve(u[darts].astype(float) / px):
            pos[: len(darts)] = np.unique(a.v, axis=0)[darts]
            # Reuse small cloak and leather swatches for the hidden linings.
            uv = (uv - uv.min(0)) / np.ptp(uv, axis=0)
            uv = ((uv - 0.5) * [18, 14] + ([401, 267] if coat else [412, 458])) / 512
            norm, tan = frame(pos, tri, uv)
            if np.linalg.norm(norm, axis=1).min() < 0.99:
                raise ValueError("Degenerate normals")
            f = np.vstack([f, len(cape) + tri])
            cape = np.r_[cape, np.full(len(pos), coat)]
            arms = np.r_[arms, np.full(len(pos), not coat)]
            for k, val in zip(
                (
                    "POSITION",
                    "NORMAL",
                    "TEXCOORD_0",
                    "TANGENT",
                    "JOINTS_0",
                    "WEIGHTS_0",
                ),
                (pos, norm, uv, tan, np.zeros((len(pos), 4)), np.zeros((len(pos), 4))),
            ):
                attrs[k] = np.concatenate([attrs[k], val.astype(attrs[k].dtype)])
    xyz = attrs["POSITION"] * px
    flat = np.unique(a.v, axis=0)
    seam = np.unique(border)
    loose = np.concatenate([q[1:-1] for q in underarms(u, border)])
    fixed = np.setdiff1d(seam, loose)
    _, merge = np.unique(
        np.vstack([attrs["POSITION"], flat[fixed], flat[loose]]),
        axis=0,
        return_inverse=True,
    )
    merge = merge.ravel()
    cape |= np.isin(merge[: len(cape)], merge[len(cape) : len(cape) + len(fixed)])
    arms |= ~cape & np.isin(merge[: len(cape)], merge[len(cape) + len(fixed) :])

    _, iv = np.unique(np.column_stack([xyz, cape]), axis=0, return_inverse=True)
    F = iv.ravel()[f]
    edges = np.column_stack([F.ravel(), np.roll(F, 1, 1).ravel()])
    graph = sparse.coo_matrix(
        (np.ones(len(edges)), edges.T), shape=(iv.max() + 1,) * 2
    ).tocsr()
    low = np.unique(iv.ravel()[xyz[:, 1] < 39.0])
    _, groups = connected_components(graph[low][:, low], directed=False)
    branches = np.unique(
        iv.ravel()[(np.abs(xyz[:, 0]) > 13.0) & (xyz[:, 1] < 36.0) & ~cape]
    )
    seeds = np.unique(groups[np.isin(low, branches)])
    if len(seeds) != 2:
        raise ValueError("Expected independent lower sleeves")
    test = np.zeros(iv.size, bool)
    test[low] = np.isin(groups, seeds)
    arms |= test[iv.ravel()]
    arms &= ~cape
    return attrs, f, cape, arms


positions = np.array([39.0, 34.0, 29.0, 24.0, 18.0, 11.0, 5.0])


def smooth(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3.0 - 2 * x)


def cloth_weights(a, attrs, cape, arms, px, f):
    """Bind each sleeve to its arm and the cloth to horizontal sections of the mantle."""

    def j(name):
        return a.ids.index(a.names[name])

    J = attrs["JOINTS_0"]
    W = attrs["WEIGHTS_0"]
    w = np.zeros((len(J), len(a.ids)))
    np.add.at(w, (np.arange(len(w))[:, None], J), W)
    x, y, z = attrs["POSITION"].T * px
    X = abs(x)
    panels = [i for i, id in enumerate(a.ids) if "Cape" in a.nodes[id].name]
    if len(panels) != len(positions):
        raise ValueError("Expected seven existing cloth helpers")
    # reassign stray old panel weights at the belt
    for i in panels:
        anchor = a.nodes[a.ids[i]].name.replace("Cape", "").replace("Panel", "")
        w[:, j(anchor)] += w[:, i]
    w[:, panels] = 0
    # torso follows upper spine, with blend to chest at collar
    upper = (~cape) & ~arms & (y >= 38.5) & (y < 48.8)
    shoulder = smooth((y - 42.0) / 5.0)
    mid = smooth((y - 37.0) / 5.0)
    sleeve = (~cape) & (arms | ((X > 7.5) & (y >= 38.5) & (y < 47.5))) & (y >= 33.5)
    upper |= sleeve
    apply = smooth((y - 33.5) / 2.0) * (1.0 - smooth((y - 47.0) / 1.8)) * upper
    w *= 1.0 - apply[:, None]
    effort = smooth((X - 6.8) / 1.4)
    along = smooth((44.3 + 1.65 * smooth((z + 2.0) / 3.0) - y) / 4.0)
    effort = np.where(arms & ~cape, 1.0, effort)
    arm = effort * along * sleeve
    arm = np.where(sleeve & (y < 40), 1.0, arm)
    t = smooth((y - 37.7) / 4.3)
    for side, sgn in [("Left", 1), ("Right", -1)]:
        amount = apply * arm * (sgn * x > 0)
        w[:, j(side + "ForeArm")] += amount * (1.0 - t)
        w[:, j(side + "Arm")] += amount * t
    body = apply * (1.0 - arm)
    w[:, j("Spine02")] += body * (1.0 - mid)
    w[:, j("Spine01")] += body * mid * (1.0 - shoulder)
    w[:, j("Spine")] += body * mid * shoulder
    # uniform skin at all stitched points. Warp to spine at the top
    ticks = np.array([47.0, 42.0, *positions])
    ids = [j("Spine"), j("Spine01"), *panels]
    k = np.interp(-y[cape], -ticks, np.arange(len(ticks)))
    w[cape] = 0
    w[np.ix_(cape, ids)] = np.clip(
        1.0 - abs(k[:, None] - np.arange(len(ticks))), 0.0, 1.0
    )
    # merge all duplicated UV splits retaining the most specific influences
    _, ref, m = np.unique(
        np.column_stack([attrs["POSITION"], cape]),
        axis=0,
        return_index=True,
        return_inverse=True,
    )
    tri = m.ravel()[f]
    edges = np.column_stack([tri.ravel(), np.roll(tri, 1, 1).ravel()])
    graph = sparse.coo_matrix(
        (np.ones(len(edges)), edges.T), shape=(len(ref),) * 2
    ).tocsr()
    graph = (
        sparse.diags(1.0 / np.maximum(1.0, np.asarray(graph.sum(1)).ravel())) @ graph
    )
    # UV twins must use the same weights across all poses
    origin = w[ref]
    active = (smooth((y[ref] - 33.0) / 4.0) * smooth((50.0 - y[ref]) / 5.0))[
        :, None
    ] * 0.991
    # stray old cloth influence on armor and feet
    lost = np.zeros(len(ref))
    lost[m.ravel()[np.any(np.isin(J, panels), axis=1) & ~cape]] = 1.0
    for _ in range(2):
        lost = np.maximum(lost, (graph @ lost) > 0.0)
    active = np.maximum(active, lost[:, None] * 0.996)
    t = origin.copy()
    for _ in range(27):
        t = origin * (1.0 - active) + active * (0.1 * t + 0.9 * (graph @ t))
    w = t[m.ravel()]
    top = np.argsort(-w, axis=1, kind="stable")[:, :4]
    val = np.take_along_axis(w, top, axis=1)
    if val.sum(1).min() < 0.64:
        raise ValueError("Insufficient skin weights")
    val /= val.sum(1, keepdims=True)
    val[val < 1e-6] = 0
    val /= val.sum(1, keepdims=True)
    top[val <= 0] = 0
    J[:] = top
    W[:] = val
    return panels


def remount(a, d, attrs, f, panels):
    """Reparent cloth joints to the hips, keeping their indices and bind geometry."""
    if f.max() > np.iinfo(a.faces.dtype).max:
        raise ValueError("Cape exceeded body index range")
    p = d["meshes"][0]["primitives"][0]
    skin = d["skins"][0]
    ref = a.names["Hips"]
    inv = a.get(skin["inverseBindMatrices"]).copy()
    for j in panels:
        node = a.ids[j]
        for parent in d["nodes"]:
            if node in parent.get("children", []):
                parent["children"].remove(node)
                if not parent["children"]:
                    del parent["children"]
                break
        d["nodes"][ref]["children"].append(node)
        inv[j] = inv[a.ids.index(ref)]
    edits = {}
    for i, val in [
        (skin["inverseBindMatrices"], inv),
        (p["indices"], f.astype(a.faces.dtype).reshape(-1, 1)),
        *[(p["attributes"][k], val) for k, val in attrs.items()],
    ]:
        acc = d["accessors"][i]
        view = acc["bufferView"]
        if view in edits or d["bufferViews"][view].get("byteStride"):
            raise ValueError("Body buffer must be separate")
        acc["count"] = len(val)
        acc["byteOffset"] = 0
        edits[view] = val.tobytes()
        for key, fn in [("min", np.min), ("max", np.max)]:
            if key in acc:
                acc[key] = fn(val, axis=0).tolist()
    return compile_views(SimpleNamespace(doc=d, view=a.view), edits)


def add_pose(d, data, c, node, local):
    n = len(c["extras"]["frames"])
    axes = local[:, :3, :3]
    scale = np.linalg.norm(axes, axis=1)
    if not np.allclose(scale, 1.0, atol=1.0e-5):
        raise ValueError("Unexpected helper scale")
    for kind, t in [
        ("rotation", Rotation.from_matrix(axes).as_quat()),
        ("translation", local[:, :3, 3]),
    ]:
        append_track(
            d, data, c, (node, kind), validate(t, kind, n, c["extras"]["loop"])
        )


def clip_updates(a, d, data, panels, px, attrs, cape):
    root = a.names["Hips"]
    bind = a.transforms()
    sample = sampler(a, attrs, cape, px)
    for c in d["animations"]:
        w = world_matrices(a, leg_tracks(a, c))
        for j, g in zip(panels, turns(a, c, w, bind, px, sample(w)), strict=True):
            local = np.linalg.solve(w[:, root], g @ bind[root])
            add_pose(d, data, c, a.ids[j], local)


def mix(r1, r2, t):
    v = Rotation.from_matrix(r1.transpose(0, 2, 1) @ r2).as_rotvec()
    return r1 @ Rotation.from_rotvec(v * np.asarray(t)[..., None]).as_matrix()


def sampler(a, attrs, cape, px):
    """Voxel-sample moving boots, hips, armor and the case during playback."""
    v = attrs["POSITION"]
    shell = cape & (v[:, 1] * px < 34.0)
    body = (~cape) & (v[:, 1] * px < 31.0)

    def subset(which, res):
        i = np.flatnonzero(which)
        return i[
            np.unique(np.round(v[i] * px / res).astype(int), axis=0, return_index=True)[
                1
            ]
        ]

    hem = v[subset(shell, 1.3)] * px
    ids = subset(body, 1.45)
    p = np.column_stack([v[ids], np.ones(len(ids))])
    j = attrs["JOINTS_0"][ids]
    wt = attrs["WEIGHTS_0"][ids]
    graph = sparse.coo_matrix(
        (
            (p[:, None, :] * wt[:, :, None]).ravel(),
            (
                np.repeat(np.arange(len(p)), 16),
                (4 * j[:, :, None].astype(int) + np.arange(4)[None, None, :]).ravel(),
            ),
        ),
        shape=(len(p), len(a.ids) * 4),
    ).tocsr()

    def sample(w):
        s = w[:, a.ids] @ a.inv
        skin = (
            (graph @ s[:, :, :3].transpose(1, 3, 0, 2).reshape(len(a.ids) * 4, -1))
            .reshape(len(ids), len(w), 3)
            .transpose(1, 0, 2)
        )
        gear = w[:, a.names["Scabbard"]]
        sheath = (
            gear[:, None, :3, 3]
            - gear[:, None, :3, 1] * np.linspace(1.0, 24.75, 16)[None, :, None] / px
        )
        return np.concatenate([skin, sheath], axis=1) * px, hem

    return sample


def pitch(angle):
    return Rotation.from_rotvec(
        np.column_stack([angle, np.zeros((len(angle), 2))])
    ).as_matrix()


def filter_keys(value, c):
    v = value[:-1]
    loop = c["extras"]["loop"]
    p = np.pad(v, (1, 1), mode="wrap" if loop else "edge")
    v = 0.51 * p[1:-1] + 0.245 * (p[:-2] + p[2:])
    return np.r_[v, v[0 if loop else -1]]


def turns(a, c, w, bind, px, sample):
    """Choose the shallowest trailing angle that clears the legs and floor."""
    H = a.names["Hips"]
    T = a.names["Spine01"]

    def mt(i):
        return w[:, i] @ np.linalg.inv(bind[i])

    root = mt(H)
    chest = mt(T)
    p = root[:, :3, :3]
    r = chest[:, :3, :3]
    upright = smooth((p[:, 1, 1] - 0.23) / 0.57)
    facing = (p.transpose(0, 2, 1) @ r)[:, :, 2]
    yaw = np.arctan2(facing[:, 0], facing[:, 2])
    rear = (
        p
        @ Rotation.from_rotvec(
            np.column_stack([np.zeros(len(yaw)), yaw * 0.79, np.zeros(len(yaw))])
        ).as_matrix()
    )
    rear = mix(rear, r, 0.09)
    v, hem = sample
    floor = np.minimum(0.0, v[:, :, 1].min(1))
    pivot = np.array([0.22, 34.0, -6.0])
    anchor = (
        root[:, :3, 3] * px + p @ np.array([0.22, 34.0, 2.5]) - rear[:, :, 2] * 10.3
    )
    shift = hem - pivot
    desired = 0.045
    if "Running" in c["name"]:
        desired = 0.26
    if "Walking" in c["name"]:
        desired = 0.1

    def trial(value):
        R = rear @ pitch(value)
        clearance = (R[:, 1] @ shift.T).min(1) + anchor[:, 1] - floor
        local = (v - anchor[:, None]) @ R + pivot
        x, y, z = local.transpose(2, 0, 1)
        obstruction = -4.18 + 0.019 * x * x + 0.036 * (y - 18.0) - z
        weight = (
            smooth((16.3 - abs(x)) / 2.3)
            * smooth((33.0 - y) / 6.0)
            * smooth((y - 2.0) / 5.0)
        )
        depth = (weight * obstruction).max(1).clip(0, 12.0)
        return R, clearance, depth

    candidates = []
    losses = []
    for step in np.arange(0.0, 1.43, 0.075):
        val = upright * (desired + step)
        R, clear, depth = trial(val)
        cost = (
            step**2 * 46.0 + 3.0 * np.minimum(clear - 0.25, 0.0) ** 2 + 1.5 * depth**2
        )
        losses.append(cost)
        candidates.append(val)
    penalty = np.array(losses)
    prob = np.exp(-(penalty - penalty.min(0)) / 1.85)
    value = (prob * np.array(candidates)).sum(0) / prob.sum(0)
    value = 0.5 * value + 0.5 * filter_keys(value, c)
    # Let the lower panels gather at the floor in crouched and seated poses.
    # A rigid tilt all the way from the belt would hold the hem out like a board.
    gathering = smooth((27.0 - (anchor[:, 1] - floor)) / 10.0) * upright
    value += gathering * (np.minimum(value, 0.37) - value)
    R, clear, depth = trial(value)
    depth = filter_keys(depth, c).clip(0.0, 7.0)
    dz = depth[:, None] * R[:, :, 2]
    lift = (floor - anchor[:, 1] + dz[:, 1] - (R[:, 1] @ shift.T).min(1) + 0.18).clip(
        0.0, 16.0
    )
    lift = 0.66 * lift + 0.34 * filter_keys(lift, c)
    for h in positions:
        fromTop = float(np.clip((h - 32.0) / 10.0, 0.0, 1.0))
        c0 = np.array([0.22, h, -6.0])
        top = chest[:, :3, 3] * px + r @ c0
        upper = mix(rear, r, fromTop)
        drop = max(0.0, 34.0 - h)
        ease = float(np.clip(drop / 16.0, 0.0, 1.0))
        target = anchor + R @ (c0 - pivot) - dz * ease
        uplift = np.clip(0.07 + drop / 29.0, 0.0, 1.0)
        ratio = np.clip((drop - 9.0) / 20.0, 0.0, 1.0)
        lift_at_ring = np.maximum(0.0, floor + 1.6 - target[:, 1])
        target[:, 1] += (1.0 - gathering) * lift * uplift + gathering * lift_at_ring
        fold = np.sin(ratio * np.pi * 1.6)
        target -= R[:, :, 2] * (gathering * fold * 2.7 * ratio)[:, None]
        if h > 34.0:
            target += (rear - R) @ (c0 - pivot)
        target += (top - target) * fromTop
        rot = mix(upper, R, min(1.0, 0.2 + drop / 7.0) if h <= 34 else 0.0)
        m = root.copy()
        m[:, :3, :3] = rot
        m[:, :3, 3] = (target - rot @ c0) / px
        yield m


def dress(path: Path, output: Path, px, reference):
    """Rewrite one staged officer rig with the shared full-topology cloak."""
    a, d = subset(path, ())
    attrs, f, cape, arms = divide(a, d, px, reference)
    panels = cloth_weights(a, attrs, cape, arms, px, f)
    check_closed(attrs, f)
    data = remount(a, d, attrs, f, panels)
    clip_updates(a, d, data, panels, px, attrs, cape)
    save(output, d, data)
