"""Fit RobinTown's hood and mantle to the visible sprite contours."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.distance import cdist

from carryfit import subset
from contour_shape import constraints, unsafe_faces
from fastbake import Fast, height
from hood_fit import prop_primitive
from reconstruct_shape import observations
from repair_cast import save
from town_archery import tint
from town_cloak import write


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
        line(colored, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    parser.add_argument("--root", type=Path, default=Path("../phase2"))
    parser.add_argument("--prior", type=Path, default=Path("../inverse"))
    args = parser.parse_args()
    refine(args.src, args.dst, args.root, args.prior)
