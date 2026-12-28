"""Fit RobinTown's hood and mantle to the visible sprite contours."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.distance import cdist

from carryfit import subset
from contour_shape import constraints, unsafe_faces
from fastbake import Fast, height
from hood_fit import add_prop, prop_primitive
from reconstruct_shape import observations
from repair_cast import append_track, save, tracks_for
from town_archery import tint
from town_cloak import write
from town_playback import fold_tracks


def lined(v, n, rgb, f):
    """Give the open mantle a green lining and stitch its boundary to the outer cloth."""
    edges = np.vstack((f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]))
    _, i, count = np.unique(
        np.sort(edges, axis=1), axis=0, return_index=True, return_counts=True
    )
    a, b = edges[i[count == 1]].T
    offset = len(v)
    rim = np.vstack(
        (
            np.column_stack((b, a, a + offset)),
            np.column_stack((b, a + offset, b + offset)),
        )
    )
    color = (rgb.mean(1)[:, None] ** 0.35) * np.array([0.078, 0.235, 0.127])
    return (
        np.vstack((v, v - n * 0.004)),
        np.vstack((n, -n)),
        np.vstack((rgb, color)),
        np.vstack((f, f[:, ::-1] + offset, rim)),
    )


def line(src, dst):
    a, d = subset(src, ("",))
    data = bytearray(a.data)
    idx = a.nodes[a.names["Open cape"]].mesh
    p = a.a.meshes[idx].primitives[0]
    geom = lined(
        a.get(p.attributes.POSITION),
        a.get(p.attributes.NORMAL),
        a.get(p.attributes.COLOR_0),
        a.get(p.indices).reshape(-1, 3),
    )
    new = prop_primitive(d, data, geom)
    new["material"] = d["meshes"][idx]["primitives"][0]["material"]
    d["meshes"][idx]["primitives"][0] = new
    save(dst, d, data)


def basis(name, v):
    """Blend local corrections while pinning the neckline."""
    width = 2.3 if name == "Town hood" else 4.3
    centers = np.unique((v / width).round(), axis=0) * width
    B = np.exp(-0.5 * cdist(v, centers) ** 2 / width**2)
    B /= B.sum(1, keepdims=True)
    h = v[:, 1]
    lock = (
        np.clip((h - 6) / 5, 0, 1)
        if name == "Town hood"
        else np.clip((27 - h) / 6, 0, 1)
    )
    B *= lock[:, None]
    return B[:, np.max(B, axis=0) > 0.002]


def displacement(B, ids, jac, res):
    """Accumulate the robust least-squares system in bounded batches."""
    n = 3 * B.shape[1]
    lhs = np.eye(n) * 25
    rhs = np.zeros(n)
    for i in range(0, len(ids), 2048):
        s = slice(i, i + 2048)
        mat = np.einsum("ntk,ntj->nkj", B[ids[s]], jac[s]).reshape(-1, n)
        weight = np.minimum(2 / np.maximum(np.abs(res[s]), 1), 1) ** 2
        H = mat.T * weight
        lhs += H @ mat
        rhs += H @ res[s].clip(-1.6, 1.6)
    return B @ np.linalg.solve(lhs, rhs).reshape(-1, 3)


def bounded(v, trial, f):
    def normal(q):
        A, B, C = q[f].transpose(1, 0, 2)
        return np.cross(B - A, C - A)

    reference = normal(v)
    for weight in [1, 0.88, 0.75, 0.63, 0.5, 0.4, 0.25, 0.125]:
        q = v + (trial - v) * weight
        if not unsafe_faces(reference, normal(q)).any():
            return q
    raise ValueError("No safe cloth displacement")


def outline(src, dst):
    a, d = subset(src, ("",))
    fast = Fast(src.stem, height(src.stem), 1, model=a)
    px = fast.zoom / 2
    plan = {
        c.name: min(4, len(c.extras["frames"]))
        for c in a.a.animations
        if ("Anonymous" in c.name or "Cape" in c.name)
        and not c.name.startswith(("Shooting", "TransitionLowering"))
    }
    rows = observations(fast, src.stem, plan)
    data = bytearray(a.data)
    params = []
    selected = np.zeros(len(fast.faces) + 1, bool)
    for name in ("Town hood", "Open cape", "Fastened cape"):
        p = a.a.meshes[a.nodes[a.names[name]].mesh].primitives[0]
        ix = np.flatnonzero(fast.bones[:, 0] == a.names[name] + len(a.ids))
        v = a.get(p.attributes.POSITION)
        if not np.all(np.diff(ix) == 1) or not np.allclose(fast.v[ix, :3], v):
            raise ValueError(f"Unexpected vertex order for {name}")
        selected[1:] |= np.isin(fast.faces[:, 0], ix)
        params.append((p, ix, basis(name, v * px)))
    for _ in range(3):
        tri, jac, res = [
            np.concatenate(x)
            for x in zip(*constraints(fast, rows, selected=selected), strict=True)
        ]
        for p, ix, B in params:
            use = (tri[:, 0] >= ix[0]) & (tri[:, 0] <= ix[-1])
            ids = tri[use] - ix[0]
            keep = B.sum(1)[ids[:, 0]] > 0
            delta = displacement(B, ids[keep], jac[use][keep], res[use][keep])
            fast.v[ix, :3] += 0.75 * delta / px
    for p, ix, _ in params:
        q = bounded(
            a.get(p.attributes.POSITION),
            fast.v[ix, :3],
            a.get(p.indices).reshape(-1, 3),
        )
        write(a, d, data, p, q)
    save(dst, d, data)


def sleeve():
    """Shape the lifted mantle around the upper arm in local joint coordinates."""

    h, r = np.array(
        [
            [-6, 1],
            [-4, 7],
            [0, 10.5],
            [5, 11],
            [10, 10],
            [14, 9.5],
            [17, 9],
            [20, 9],
            [23, 8],
            [26, 6],
            [28, 1],
        ],
        float,
    ).T
    t = np.linspace(0, 2 * np.pi, 32, endpoint=False)
    y, t = np.meshgrid(h, t, indexing="ij")
    R = 1.16 * r[:, None] * (1 + 0.055 * np.cos(6 * t + y * 0.09))
    v = np.stack([R * np.cos(t) + 0.3, y, R * np.sin(t) + 2], -1).reshape(-1, 3)
    ix = np.arange(len(v)).reshape(len(h), -1)
    i, j = ix[:-1].ravel(), np.roll(ix, -1, axis=1)[:-1].ravel()
    f = np.vstack((np.c_[i, i + 32, j], np.c_[j, i + 32, j + 32]))
    # Close both ends with opposing winding.
    cap = np.c_[np.zeros(30, int), np.arange(1, 31), np.arange(2, 32)]
    f = np.vstack((f, cap, cap[:, ::-1] + len(v) - 32))
    n = np.zeros_like(v)
    A, B, C = v[f].transpose(1, 0, 2)
    for k in f.T:
        np.add.at(n, k, np.cross(B - A, C - A))
    n /= np.linalg.norm(n, axis=1, keepdims=True)
    color = np.array([0.085, 0.035, 0.008]) * (
        0.94 + 0.23 * np.cos(t * 6 + y * 0.09)
    ).reshape(-1, 1)
    return v, n, color, f


def fold(src, dst):
    a, d = subset(src, ("",))
    if "Mantle fold" in a.names:
        raise ValueError("Expected unlined mantle from town_field")
    data = bytearray(a.data)
    node = add_prop(d, data, "Mantle fold", sleeve())
    for c, clip in zip(a.a.animations, d["animations"], strict=True):
        if "Anonymous" not in c.name:
            continue
        for kind, values in fold_tracks(a, tracks_for(a, c)).items():
            append_track(d, data, clip, (node, kind), values.astype("<f4"))
    save(dst, d, data)


def refine(src, dst, root, prior):
    if src.resolve() == dst.resolve() or (dst.exists() and src.samefile(dst)):
        raise ValueError("Use a separate output GLB")
    dst.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory() as tmp:
        shaped = Path(tmp) / src.name
        colored = Path(tmp) / "colored" / src.name
        colored.parent.mkdir()
        outline(src, shaped)
        tint(shaped, colored, root, prior)
        line(colored, shaped)
        fold(shaped, colored)
        tint(colored, dst, root, prior, gear=("Mantle fold",))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    parser.add_argument("--root", type=Path, default=Path("../phase2"))
    parser.add_argument("--prior", type=Path, default=Path("../inverse"))
    args = parser.parse_args()
    refine(args.src, args.dst, args.root, args.prior)
