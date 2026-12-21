"""Transfer a fitted humanoid skin between aligned meshes, preserving the target material."""

import copy
import sys
from pathlib import Path

import numpy as np
import pygltflib as g
from scipy import sparse
from scipy.spatial import cKDTree

from batches import actors
from skin import Actor, File

# Match silhouette, arm spread and garment length. Relative height compensates
# for headdresses and feathers above the skull.
DONOR = {
    "WomanCivilianRich": ("WomanCivilianFriend", 1.0),
    "ManCivilianOld": ("ManCivilianPoor", 1.0),
    "Child": ("ManCivilianFriend", 0.94),
    "Mendicant": ("Archer03", 0.99),
    "MerryManA": ("Soldier A03", 0.975),
    "MerryManB": ("LittleJohn", 0.985),
    "MerryManC": ("LittleJohn", 1.0),
    "MerryManBow": ("Archer03", 1.0),
    "MerryManStaff": ("Archer03", 1.0),
    "RobinTown": ("Soldier A03", 0.90),
    "Guisbourne": ("Officier B03", 1.0),
    "Sherif": ("Officer03", 1.0),
    "Scatlock": ("Crossbowman03", 0.99),
    "Longchamp": ("Stuteley", 1.0),
    "PrinceJohn": ("Officer03", 0.98),
    "Ranulph": ("ManCivilianPoor", 1.0),
    "Godwin": ("Soldier A03", 1.0),
    "Allan": ("ManCivilianPoor", 0.98),
    "TaxeCollector": ("LittleJohn", 1.0),
    "Priest": ("Friar Tuck", 1.0),
    "MarianneWedding": ("LadyMarian", 1.0),
    "Longchamp Dead": ("ManCivilianFriend", 1.0),
}


def register(source, target, height):
    # Moving horizontal slabs estimate the side-to-side stretch and the
    # centreline in depth. Avoid letting long skirts drag knees outwards.
    levels = np.linspace(0.03, 0.94, 24)

    def profile(v):
        row = []
        for y in levels:
            sl = v[np.abs(v[:, 1] - y) < 0.048]
            xl, xr = np.quantile(sl[:, 0], [0.01, 0.99])
            front = np.quantile(sl[:, 2], [0.07, 0.93]).mean()
            row.append([(xr - xl) / 2, (xl + xr) / 2, front])
        return np.array(row)

    src = profile(source * height)
    dst = profile(target)
    scale = np.clip(dst[:, 0] / src[:, 0], 0.78, 1.22)
    shift = np.clip(dst[:, 1:] - src[:, 1:], -0.045, 0.045)

    def smooth(a):
        return np.convolve(
            np.pad(a, 2, mode="edge"), [0.08, 0.24, 0.36, 0.24, 0.08], "valid"
        )

    def deform(v):
        w = v * height
        w[:, 0] *= np.interp(w[:, 1], levels, smooth(scale))
        for i, j in enumerate((0, 2)):
            w[:, j] += np.interp(w[:, 1], levels, smooth(shift[:, i]))
        return w

    return deform


def transfer(m, points, target, tri, name):
    src = np.zeros((len(points), len(m.ids)), np.float32)
    np.add.at(src, (np.arange(len(points))[:, None], m.j), m.w)
    dist, neighbors = cKDTree(points).query(target, k=10)
    factor = 1 / (0.00003 + dist**2)
    W = np.einsum(
        "nk,nkj->nj", factor / factor.sum(1, keepdims=True), src[neighbors]
    ).astype("f")
    # Smooth along the surface so weight gradients respect separate limbs.
    # Coincident UV seam vertices must agree throughout deformation.
    p, ids = np.unique(target.round(6), axis=0, return_inverse=True)
    ids = ids.ravel()
    gather = sparse.csr_matrix((np.ones(len(ids), "f"), (ids, np.arange(len(ids)))))
    W = (gather @ W) / np.asarray(gather.sum(axis=1))
    face = ids[tri]
    # At the waist the sleeves may be closer to a belt pouch than to the
    # matching donor arm. Find the lower robe via its connected surface.
    if name in ("Priest", "TaxeCollector", "Mendicant"):
        limit = 0.597 if name == "Priest" else 0.64
        low = face[(p[face, 1] < limit).all(axis=1)]
        graph = sparse.coo_matrix(
            (np.ones(low.size), (low.ravel(), np.roll(low, 1, 1).ravel())),
            shape=(len(p), len(p)),
        )
        _, label = sparse.csgraph.connected_components(graph, directed=False)
        body = label == np.bincount(label).argmax()
        arm = [
            i
            for i, joint in enumerate(m.ids)
            if m.nodes[joint].name.endswith(("Arm", "Hand", "Shoulder"))
        ]
        hip = m.ids.index(m.names["Hips"])
        mass = W[:, arm].sum(axis=1) * body
        W[np.ix_(body, arm)] = 0
        W[:, hip] += mass
        for sign, side in [(1, "Left"), (-1, "Right")]:
            sel = (
                (~body)
                & (p[:, 0] * sign > 0.10)
                & (p[:, 1] < limit - 0.005)
                & (p[:, 1] > 0.40)
            )
            assert sel.sum() > 350, (name, side, "sleeve fused to torso")
            hand = m.ids.index(m.names[side + "Hand"])
            forearm = m.ids.index(m.names[side + "ForeArm"])
            w = np.clip((0.55 - p[sel, 1]) / 0.053, 0, 1)
            W[sel] = 0
            W[sel, hand] = w
            W[sel, forearm] = 1 - w
    if name == "WomanCivilianRich":
        # The hem is a continuous surface that bridges both legs. Blend the
        # two shins across its width, keeping the shoes on their own ankles.
        x, y, z = p.T
        hem = np.clip((0.46 - y) / 0.11, 0, 1)
        shoe = np.clip((0.094 - y) / 0.045, 0, 1) * np.clip((z + 0.025) / 0.07, 0, 1)
        hem *= 1 - shoe
        W *= 1 - hem[:, None]
        knee = np.clip((0.42 - y) / 0.21, 0, 1) * 0.86
        for sign, side in [(1, "Left"), (-1, "Right")]:
            share = hem * (0.5 + 0.47 * np.tanh(sign * x / 0.105))
            W[:, m.ids.index(m.names[side + "Leg"])] += share * knee
            W[:, m.ids.index(m.names[side + "UpLeg"])] += share * (1 - knee)
    A = sparse.coo_matrix(
        (np.ones(face.size, "f"), (face.ravel(), np.roll(face, 1, axis=1).ravel())),
        shape=(len(W), len(W)),
    ).tocsr()
    A = A + A.T
    degree = np.asarray(A.sum(axis=1)).clip(min=1)
    for _ in range(5):
        W = 0.55 * W + 0.45 * (A @ W) / degree
    j = np.argsort(-W, axis=1)[:, :4]
    w = np.take_along_axis(W, j, axis=1)
    w /= w.sum(axis=1, keepdims=True)
    assert np.isfinite(w).all()
    return j[ids].astype("<u2"), w[ids].astype("<f4")


def build(name):
    folder = Path("jobs") / name
    if (folder / "rig.glb").exists():
        print(f"Skipping {name}, rig.glb already exists")
        return
    if not (folder / "aligned.glb").is_file():
        raise FileNotFoundError(folder / "aligned.glb")
    f = File(str(folder / "aligned.glb"))
    doc = f.a
    assert len(doc.meshes) == len(doc.meshes[0].primitives) == 1
    pr = doc.meshes[0].primitives[0]
    attr = pr.attributes
    raw = f.get(attr.POSITION)
    H = actors[name]
    target = (raw - [0, raw[:, 1].min(), 0]) / np.ptp(raw[:, 1])
    donor, rel = DONOR[name]
    m = Actor(str(Path("jobs") / donor / "rig.glb"))
    size = np.ptp(m.v[:, 1])
    origin = np.array([0, m.v[:, 1].min(), 0])
    src = (m.v - origin) / size
    warp = register(src, target, rel)
    joints, weights = transfer(
        m, warp(src), target, f.get(pr.indices).reshape(-1, 3), name
    )
    doc.nodes = copy.deepcopy(m.nodes)
    doc.scenes = copy.deepcopy(m.a.scenes)
    doc.scene = m.a.scene
    doc.skins = copy.deepcopy(m.a.skins)
    M = m.transforms()
    parent = {c: i for i, n in enumerate(m.nodes) for c in n.children}
    M[m.ids, :3, 3] = warp((M[m.ids, :3, 3] - origin) / size) * H
    for j in m.ids:
        doc.nodes[j].translation = (np.linalg.inv(M[parent[j]]) @ M[j])[:3, 3].tolist()

    blob = bytearray(f.data)

    def append(v, typ, component=5126):
        blob.extend(bytes(-len(blob) % 4))
        doc.bufferViews.append(
            g.BufferView(buffer=0, byteOffset=len(blob), byteLength=v.nbytes)
        )
        doc.accessors.append(
            g.Accessor(
                bufferView=len(doc.bufferViews) - 1,
                componentType=component,
                count=len(v),
                type=typ,
            )
        )
        blob.extend(v.tobytes())
        return len(doc.accessors) - 1

    pos = (target * H).astype("<f4")
    acc = doc.accessors[attr.POSITION]
    view = doc.bufferViews[acc.bufferView]
    assert not view.byteStride
    off = (view.byteOffset or 0) + (acc.byteOffset or 0)
    blob[off : off + pos.nbytes] = pos.tobytes()
    acc.min = pos.min(0).tolist()
    acc.max = pos.max(0).tolist()
    attr.JOINTS_0 = append(joints, "VEC4", 5123)
    attr.WEIGHTS_0 = append(weights, "VEC4")
    inv = np.linalg.inv(M[m.ids]).transpose(0, 2, 1).astype("<f4")
    doc.skins[0].inverseBindMatrices = append(inv, "MAT4")
    doc.buffers[0].byteLength = len(blob)
    doc.set_binary_blob(bytes(blob))
    tmp = folder / "local.pending.glb"
    doc.save_binary(str(tmp))
    check = Actor(str(tmp))
    delta = np.max(np.abs(check.skin(check.transforms()) - pos))
    assert delta < 1e-5 and abs(np.ptp(check.v[:, 1]) - H) < 1e-5
    assert all(check.view(im.bufferView) == f.view(im.bufferView) for im in doc.images)
    tmp.replace(folder / "local.glb")
    print(name, donor, len(pos), round(H, 3), float(delta), flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 1:
        raise SystemExit("Supply one or more bank names to fit")
    for name in sys.argv[1:]:
        if name not in DONOR:
            raise SystemExit(f"No donor configured for {name}")
        build(name)
