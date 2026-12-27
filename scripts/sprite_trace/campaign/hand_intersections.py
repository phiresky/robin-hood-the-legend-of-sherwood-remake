"""Detect intersections between the skinned hand surfaces at every animation key."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from batches import height, reference_height
from carryfit import subset
from crossbow_recovery import _world
from repair_cast import tracks_for


def crosses(a, b):
    # Test each open edge against the interior of the opposing triangle.
    def dot(x, y):
        return np.einsum("...i,...i->...", x, y)

    orig = a
    edge = np.roll(a, -1, axis=1) - orig
    x, y, z = b.transpose(1, 0, 2)[:, :, None, :]
    u = y - x
    v = z - x
    p = np.cross(edge, v)
    det = dot(p, u)
    ok = np.abs(det) > 1e-10
    den = np.where(ok, det, 1)
    t = orig - x
    q = np.cross(t, u)
    s = dot(p, t) / den
    r = dot(q, edge) / den
    d = dot(q, v) / den
    return (ok & (s > 0) & (r > 0) & (s + r < 1) & (d > 0) & (d < 1)).any(1)


def contacts(a, b):
    if np.any(a.max((0, 1)) < b.min((0, 1))) or np.any(b.max((0, 1)) < a.min((0, 1))):
        return 0
    x = a.mean(1)
    y = b.mean(1)
    rx = np.linalg.norm(a - x[:, None], axis=2).max(1)
    ry = np.linalg.norm(b - y[:, None], axis=2).max(1)
    ij = cKDTree(x).sparse_distance_matrix(
        cKDTree(y), rx.max() + ry.max(), output_type="coo_matrix"
    )
    valid = ij.data <= rx[ij.row] + ry[ij.col]
    l = a[ij.row[valid]]
    r = b[ij.col[valid]]
    return int(np.sum(crosses(l, r) | crosses(r, l)))


def regions(a):
    # Include the boundaries of triangles that cross the wrist weights.
    masks = [
        np.where(a.j == a.ids.index(a.names[s + "Hand"]), a.w, 0).sum(1) > 0.55
        for s in ("Left", "Right")
    ]
    use = np.unique(a.faces[(masks[0] | masks[1])[a.faces].any(1)])
    faces = [np.searchsorted(use, a.faces[m[a.faces].any(1)]) for m in masks]
    return use, faces


def count(a, w, px, region):
    use, faces = region
    M = (w[a.ids] @ a.inv)[:, :3]
    v = np.einsum("vijk,vi,vk->vj", M[a.j[use]], a.w[use], a.coords[use]) * px
    return contacts(v[faces[0]], v[faces[1]])


def audit(src):
    a, _ = subset(src, ("",))
    px = height(src.stem) / reference_height(a.a.asset.extras, np.ptp(a.v[:, 1]))
    region = regions(a)
    table = []
    for c in a.a.animations:
        tr = tracks_for(a, c)
        for k in range(len(c.extras["frames"])):
            w = _world(a, tr, k)
            n = count(a, w, px, region)
            if n:
                table.append([n, c.name, k])
    return sorted(table, reverse=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("report", type=Path)
    a = p.parse_args()
    if a.src.resolve() == a.report.resolve():
        p.error("Use a separate report path")
    table = audit(a.src)
    a.report.write_text(
        json.dumps(
            [{"pairs": n, "action": action, "key": key} for n, action, key in table],
            indent=2,
        )
    )
    print(
        a.src.stem,
        len(table),
        "affected keys,",
        sum(t[0] for t in table),
        "crossing triangle pairs",
    )
