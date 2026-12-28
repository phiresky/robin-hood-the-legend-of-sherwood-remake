"""Trace forest Robin's arrow from the quiver to the bowstring and back."""

from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.spatial import cKDTree
from scipy.spatial.distance import cdist
from scipy.spatial.transform import Rotation

from carryfit import subset
from fidelity import embedded_frames
from forest_archery import ACTIONS, LEVEL, SHOT, arrow, strings, support
from forest_sling import quiver
from forest_staff import hold
from halberd import prop_scale
from pose_matches import signature
from reconstruct_bow import _axes, _hide
from repair_cast import append_track, refit, save, tracks_for, validate
from stock_playback import sample_tracks, world_matrices

LOAD = "TransitionLoadingBow"
UNLOAD = "TransitionUnloadBow"
ORDER = {LOAD: tuple(range(7)), UNLOAD: (5, 3, 2, 1, 0)}
# Rotation in radians, wrist and arrow tail in native pixel units.
HAND = {
    2: (
        [0.02538576, 0.04526225, -0.1674166],
        [4.2934995, 55.10645729, -12.73910348],
        [8.33714642, 55.98071154, -13.43564557],
    ),
    3: (
        [0.00302784, 0.06918651, 0.15533953],
        [-5.3650931, 46.67000098, 3.36134202],
        [-5.28879674, 47.42244734, 8.1026772],
    ),
    4: (
        [0.2379174, 0.10109762, 0.10961735],
        [-4.19983406, 39.87705765, 8.50884115],
        [-4.4826582, 36.3746927, 11.32990885],
    ),
    5: (
        [0.0203187, 0.06850103, 0.19813401],
        [-4.50745239, 38.14907886, 5.68563068],
        [-5.02098095, 38.52277786, 10.02324133],
    ),
}


def prepare(a, clips, turn, px):
    tr = {key: v.copy() for key, v in tracks_for(a, clips[LOAD]).items()}
    n = len(turn)
    for j, key in enumerate(["Shoulder", "Arm", "ForeArm", "Hand"]):
        v = tr["Left" + key, "rotation"]
        v[:n] = (Rotation.from_quat(v[:n]) * Rotation.from_matrix(turn[:, j])).as_quat()
    for key, v in tracks_for(a, clips["WaitingSword"]).items():
        if key[0].startswith("LeftCurl"):
            tr[key] = np.tile(v[0], (n + 1, 1))
        if key[0].startswith("RightCurl"):
            curl = Rotation.from_rotvec(
                0.80 * Rotation.from_quat(v[0]).as_rotvec()
            ).as_quat()
            tr[key] = np.tile(curl, (n + 1, 1))
    w = world_matrices(a, tr)[:-1]
    h = a.names["RightHand"]
    for k, (rot, wrist, _) in HAND.items():
        w[k, h, :3, :3] = Rotation.from_rotvec(rot).as_matrix() @ w[k, h, :3, :3]
        w[k, h, :3, 3] = np.asarray(wrist) / px
    hold(a, tr, w, px, ["Right"])
    for k, m in enumerate(world_matrices(a, tr)[1 : n - 1], 1):
        pos = m[a.names["LeftGrasp"], :3, 3]
        tr["Bow", "translation"][k] = pos
        B = m[a.names["Bow"], :3, :3]
        rest = pos - 8.19 * B[:, 2] / px
        draw = np.asarray(HAND[k][2]) / px if k in HAND else rest
        if k in (2, 3):
            axis = (
                quiver(a, m, px)[0].mean(0) + [2.2, 0.0, -2.0] - draw * px
                if k == 2
                else np.array([-0.29, -0.65, 0.85])
            )
            axis /= np.linalg.norm(axis)
            tr["ExtractionArrow", "translation"][k] = draw + 0.815 * axis
            tr["ExtractionArrow", "rotation"][k] = _axes(axis, B[:, 1])
        elif k >= 4:
            arrow(tr, k, B, pos, draw, px)
        strings(tr, k, B, rest, draw if k >= 4 else rest, px)
    return tr


def verify(bank, clips):
    refs = {
        n: embedded_frames(Path("CastViewer/assets"), bank, clips[n].extras["actionId"])
        for n in (*ORDER, LEVEL, SHOT)
    }
    for name, order in ORDER.items():
        if len(clips[name].extras["frames"]) != len(order):
            raise ValueError(f"{name} timing changed")
        for i, k in enumerate(order):
            if signature(refs[name], i) != signature(refs[LOAD], k):
                raise ValueError(f"{name} key {i} no longer matches load key {k}")
    if signature(refs[LOAD], 0) != signature(refs[SHOT], 3) or signature(
        refs[LOAD], 6
    ) != signature(refs[LEVEL], 0):
        raise ValueError("Bow loading endpoints changed")


def assemble(src, base, dst):
    a, d = subset(src, ("",))
    clips = {c.name: c for c in a.a.animations}
    verify(src.stem, clips)
    px = prop_scale(a, src.stem)
    turn = support(a, d, src, px, ORDER)
    load = prepare(a, clips, turn[LOAD], px)
    b, _ = subset(base, (SHOT, LEVEL))
    poses = {c.name: tracks_for(b, c) for c in b.a.animations}

    def apply(bank, c, actor, tr, orig):
        n = len(c.extras["frames"])
        for k, j in enumerate(ORDER[c.name]):
            donor, i = (
                (poses[SHOT], 3)
                if j == 0
                else (poses[LEVEL], 0) if j == 6 else (load, j)
            )
            for key, v in donor.items():
                if key not in tr:
                    if "Curl" not in key[0]:
                        raise ValueError(key)
                    tr[key] = np.tile([0.0, 0.0, 0.0, 1.0], (n + 1, 1))
                tr[key][k] = v[i]
        _hide(tr, "ExtractionArrow", n)
        if c.name == UNLOAD:
            # The scale hides the arrow on this key. Keep its tip inside
            # the case during the last visible fraction of the return.
            tr["ExtractionArrow", "translation"][3] = [
                0.32583744,
                0.64759173,
                -0.07039376,
            ]
            tr["ExtractionArrow", "rotation"][3] = [
                -0.52579335,
                0.13337338,
                0.83539639,
                -0.08868919,
            ]

    refit(base, dst, only=set(ORDER), hook=apply)


def mount(src, dst):
    """Add a rigid spine child so the case clears both shoulders during archery."""
    names = ACTIONS | set(ORDER)
    a, d = subset(src, tuple(names))
    px = prop_scale(a, src.stem)
    if "Quiver mount" in a.names:
        raise ValueError("Already mounted")
    data = bytearray(a.data)
    skin = d["skins"][0]
    spine = a.names["Spine"]
    i = skin["joints"].index(spine)
    node = len(d["nodes"])
    p = next(
        p["attributes"]
        for p in d["meshes"][0]["primitives"]
        if d["materials"][p["material"]]["name"] == "Quiver and arrows"
    )
    j = a.get(p["JOINTS_0"]).copy()
    if not np.all(j[a.get(p["WEIGHTS_0"]) > 0] == i):
        raise ValueError("Expected rigid spine weights")
    j[j == i] = len(skin["joints"])
    acc = d["accessors"][p["JOINTS_0"]]
    view = d["bufferViews"][acc["bufferView"]]
    if (
        j.nbytes != view["byteLength"]
        or acc.get("byteOffset", 0)
        or acc["componentType"] != 5123
    ):
        raise ValueError("Expected packed quiver joints")
    start = view.get("byteOffset", 0)
    data[start : start + j.nbytes] = j.tobytes()
    inv = a.get(skin["inverseBindMatrices"])
    inv = np.concatenate((inv, inv[i : i + 1])).astype("<f4")
    acc = d["accessors"][skin["inverseBindMatrices"]]
    acc.update(bufferView=len(d["bufferViews"]), count=len(inv))
    d["bufferViews"].append(
        {"buffer": 0, "byteOffset": len(data), "byteLength": inv.nbytes}
    )
    data.extend(inv.tobytes())
    skin["joints"].append(node)
    d["nodes"][spine]["children"].append(node)
    d["nodes"].append({"name": "Quiver mount"})
    ready = [-0.30263, -0.66445, -3.17812, 0.083248, 0.046331, -0.011984]
    lowered = [-0.323406, -0.244422, -2.793251, -0.137649, -0.083638, -0.061334]
    # Fitted jointly across both shots, the elevation change and loading.
    m = world_matrices(a, tracks_for(a, a.a.animations[0]))[0]
    center = np.linalg.solve(m[spine], np.r_[quiver(a, m, px)[0].mean(0) / px, 1.0])[:3]
    scale = px * np.linalg.norm(m[spine, :3, :3], axis=0)
    for clip in d["animations"]:
        name = clip["name"]
        if name not in names:
            continue
        n = len(clip["extras"]["frames"])
        # Keep the bottom against the back while reaching up. Let it swing
        # clear of the stowed staff as the torso turns into the shot.
        values = np.tile(ready, (n + 1, 1))
        if name in ORDER:
            for k, j in enumerate(ORDER[name]):
                if j <= 3:
                    values[k] = lowered
        elif name.startswith(SHOT):
            values[3] = lowered
        rot = Rotation.from_rotvec(values[:, 3:])
        pos = center - rot.apply(center) + values[:, :3] / scale
        for kind, track in (("rotation", rot.as_quat()), ("translation", pos)):
            append_track(d, data, clip, (node, kind), validate(track, kind, n, False))
    save(dst, d, data)


def refine(src, base, dst):
    if (
        dst.resolve() in (src.resolve(), base.resolve())
        or src.name != "RobinHood.glb"
        or dst.name != src.name
        or base.name != src.name
    ):
        raise ValueError("Expected forest Robin and separate output")
    dst.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        stage = Path(tmp) / src.name
        assemble(src, base, stage)
        mount(stage, dst)


def reach(a, c, tr, steps, px):
    t = sample_tracks(a, c, tr, steps)
    order = ORDER[c.name]
    w = world_matrices(a, t)
    goal = w[:-1].copy()
    h = a.names["RightHand"]
    for i, m in enumerate(w[: (len(order) - 1) * steps]):
        j, r = divmod(i, steps)
        k = min(order[j : j + 2])
        phase = r / steps if order[j] == k else 1 - r / steps
        delta = np.array(
            [
                [-3.0, 7.0, -2.0],
                [-0.5, 2.0, -1.6],
                [4.0, 10.0, -5.0],
                [-1.0, 0.5, 0.0],
                [-0.6, 0.0, 0.0],
                [-1.4, 0.0, 0.2],
            ]
        )[k]
        goal[i, h, :3, 3] += delta * np.sin(np.pi * phase) / px
    hold(a, t, goal, px, ["Right"])
    for key in t:
        t[key][::steps] = tr[key]
    w = world_matrices(a, t)
    ids = (
        np.isin(
            a.j,
            [
                i
                for i, j in enumerate(a.ids)
                if (a.nodes[j].name or "").startswith("RightCurl")
                or a.nodes[j].name == "RightHand"
            ],
        )
        * a.w
    ).sum(1) > 0.55
    A = "ExtractionArrow"
    pins = {}
    for j, k in enumerate(order):
        if k < 2:
            continue
        M = w[j * steps, a.names[A]]
        tail = (M[:3, 3] - 0.54 * M[:3, 1]) * px
        skin = a.skin(w[j * steps])[ids] * px
        vertex = np.linalg.norm(skin - tail, axis=1).argmin()
        pins[k] = (vertex, tail - skin[vertex])
    for i, m in enumerate(w[: (len(order) - 1) * steps]):
        j, r = divmod(i, steps)
        if not r:
            continue
        k = min(order[j : j + 2])
        u = r / steps if order[j] == k else 1 - r / steps
        pos = m[a.names["LeftGrasp"], :3, 3]
        t["Bow", "translation"][i] = pos
        B = m[a.names["Bow"], :3, :3]
        rest = pos - 8.19 * B[:, 2] / px
        draw = rest
        if t[A, "scale"][i].any():
            skin = a.skin(m)[ids] * px
            ray = Rotation.from_quat(t[A, "rotation"][i]).as_matrix()[:, 1]
            if k == 2:
                ray += np.sin(np.pi * u) * np.array([0.62 - 1.7 * u, 1.0, -1.48])
                ray /= np.linalg.norm(ray)
            if k == 3:
                ray -= np.sin(np.pi * u) * np.array([0.24, 0.0, 0.0])
                ray /= np.linalg.norm(ray)
            p1, o1 = pins[max(2, k)]
            p2, o2 = pins[max(order[j : j + 2])]
            draw = ((1 - u) * (skin[p1] + o1) + u * (skin[p2] + o2)) / px
            if k == 5:
                draw += np.sin(np.pi * u) * np.array([-0.19, 0.0, 0.23]) / px
            if k == 1:
                ray = quiver(a, m, px)[0].mean(0) - draw * px + [-0.55, 0.0, -0.25]
                ray /= np.linalg.norm(ray)
            if k >= 4:
                arrow(t, i, B, pos, draw, px)
            else:
                t[A, "translation"][i] = draw + 0.815 * ray
                t[A, "rotation"][i] = _axes(ray, B[:, 1])
        strings(
            t,
            i,
            B,
            rest,
            (
                draw
                if k >= 4
                else rest + (draw - rest) * max(0, (u - 0.5) * 2) if k == 3 else rest
            ),
            px,
        )
    return t, ids


def contact_path(a, w, ids, steps, px):
    """Find a smooth path across exposed glove vertices for the returning arrow."""
    rng = np.random.default_rng(16)
    normals = rng.normal(size=(1300, 3))
    normals /= np.linalg.norm(normals, axis=1, keepdims=True)
    chain = []
    for k in range(steps, 3 * steps):
        m = w[k]
        A = m[a.names["ExtractionArrow"]]
        ray = A[:3, 1] / np.linalg.norm(A[:3, 1])
        tail = (A[:3, 3] - 0.54 * A[:3, 1]) * px
        skin = a.skin(m) * px
        hand = skin[ids]
        normals2 = normals[normals @ ray > 0.05]
        pts = hand[np.argmax(hand @ normals2.T, axis=0)] + normals2 * 0.385
        pts = pts[np.unique(np.round(pts * 4), axis=0, return_index=True)[1]]
        if k in (steps, 2 * steps):
            pts = tail[None]
        tree = cKDTree(skin)
        test = pts[:, None] + np.linspace(0.1, 27.8, 53)[None, :, None] * ray
        dist = tree.query(test, distance_upper_bound=1.0)[0].min(axis=1)
        cost = (np.maximum(0.66 - dist, 0) ** 2) * 1e3 + 0.0015 * np.sum(
            (pts - tail) ** 2, axis=1
        )
        if chain:
            d = cdist(pts, chain[-1][0])
            loss = chain[-1][1][None] + d**2 + 20 * np.maximum(0, d - 0.93) ** 2
            parent = loss.argmin(1)
            cost += loss.min(1)
        else:
            parent = None
        chain.append((pts, cost, parent))
    path = []
    j = chain[-1][1].argmin()
    for pts, cost, parent in chain[::-1]:
        path.append(pts[j])
        if parent is not None:
            j = parent[j]
    path = np.array(path[::-1])
    return gaussian_filter1d(path, 0.85, axis=0, mode="nearest")


def playback(a, steps, px):
    clips = {c.name: c for c in a.a.animations}
    result = {}
    for name in (UNLOAD, LOAD):
        c = clips[name]
        tr = tracks_for(a, c)
        if ("Quiver mount", "translation") not in tr:
            return {}
        t, ids = reach(a, c, tr, steps, px)
        if name == UNLOAD:
            curve = contact_path(a, world_matrices(a, t), ids, steps, px)
        for j, target in enumerate(curve):
            i = steps + j if name == UNLOAD else 3 * steps - j
            if j % steps and (i > 2 * steps or name == UNLOAD):
                ray = Rotation.from_quat(
                    t["ExtractionArrow", "rotation"][i]
                ).as_matrix()[:, 1]
                t["ExtractionArrow", "translation"][i] = target / px + 0.815 * ray
        result[name] = t
    return result
