"""Test hand-to-hand and hand-to-body contacts on skinned animation frames."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from batches import height, reference_height
from carryfit import subset
from crossbow_recovery import _world
from mesh_contacts import first_pair, first_self_pair
from repair_cast import tracks_for
from skin import skin_frames, skin_rows
from wrist_join import Surface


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


def hand_mask(a, side, *, forearm=False):
    parts = (side + "Hand", side + "ForeArm") if forearm else (side + "Hand",)
    slots = [
        i
        for i, n in enumerate(a.ids)
        if a.nodes[n].name in parts or (a.nodes[n].name or "").startswith(side + "Curl")
    ]
    return np.where(np.isin(a.j, slots), a.w, 0).sum(1) > 0.55


class HandClearance:
    """Find a crossing between a glove and another part of the same body.

    Test the glove and optionally the forearm. Exclude the whole connected
    arm on the other surface so its own seams cannot trigger a collision.
    """

    def __init__(self, a, side, *, forearm=False):
        if side not in ("Left", "Right"):
            raise ValueError(f"Unknown hand side {side!r}")
        hand = hand_mask(a, side, forearm=forearm)
        joints = tuple(
            side + name for name in ("Shoulder", "Arm", "ForeArm", "Hand", "Curl")
        )
        slots = [
            i for i, n in enumerate(a.ids) if (a.nodes[n].name or "").startswith(joints)
        ]
        arm = np.where(np.isin(a.j, slots), a.w, 0).sum(1) > 0.45
        glove = a.faces[hand[a.faces].all(1)]
        self.indices = np.flatnonzero(~arm[a.faces].any(1))
        if not len(glove) or not len(self.indices):
            raise ValueError(f"Missing hand or body faces for {side}")
        self.node = a.names[side + ("ForeArm" if forearm else "Hand")]
        self.vertices, faces = np.unique(glove, return_inverse=True)
        self.glove = faces.reshape(-1, 3).astype(np.uint32)
        self.body = a.faces[self.indices].astype(np.uint32)

    def first(self, skin, world):
        """Return the index of the crossed body face in the original mesh."""
        basis = world[self.node, :3, :3]
        lengths = np.linalg.norm(basis, axis=0)
        if np.any(lengths < 1e-8):
            raise ValueError("Degenerate hand frame")
        pair = first_pair(
            skin[self.vertices], self.glove, basis / lengths, skin, self.body
        )
        return None if pair is None else int(self.indices[pair[1]])

    def first_self_crossing(self, actor, world):
        """Return the first frame and glove faces that cross away from UV seams."""
        patch = Surface.weld(actor.v[self.vertices], self.glove)
        rows = skin_rows(actor, self.vertices[patch.first])
        for index, v in enumerate(skin_frames(actor, world, 100, rows)):
            pair = first_self_pair(v, patch.faces)
            if pair is not None:
                return index, pair
        return None


def regions(a):
    # Include the boundaries of triangles that cross the wrist weights.
    masks = [hand_mask(a, s) for s in ("Left", "Right")]
    use = np.unique(a.faces[(masks[0] | masks[1])[a.faces].any(1)])
    faces = [np.searchsorted(use, a.faces[m[a.faces].any(1)]) for m in masks]
    return use, faces


def count(a, w, px, region):
    use, faces = region
    M = (w[a.ids] @ a.inv)[:, :3]
    v = np.einsum("vijk,vi,vk->vj", M[a.j[use]], a.w[use], a.coords[use]) * px
    return contacts(v[faces[0]], v[faces[1]])


class HandSurfaces:
    """Skin the two hand regions together for dense playback checks."""

    def __init__(self, a):
        use, self.faces = regions(a)
        self.vertices = [np.unique(f) for f in self.faces]
        if any(len(v) == 0 for v in self.vertices):
            raise ValueError("No hand surface found")
        j = a.j[use]
        bones, slots = np.unique(j, return_inverse=True)
        self.nodes = np.asarray(a.ids)[bones]
        self.inv = a.inv[bones]
        # Fold the weights into the homogeneous coordinates once. This
        # leaves one matrix product for all vertices at all sample times.
        x = np.zeros((len(use), len(bones), 4))
        np.add.at(
            x,
            (np.arange(len(use))[:, None], slots.reshape(j.shape)),
            a.w[use, :, None] * a.coords[use, None, :],
        )
        self.weights = x.reshape(len(use), -1)

    def intersections(self, world, px):
        for start in range(0, len(world), 128):
            m = (world[start : start + 128, self.nodes] @ self.inv)[:, :, :3]
            v = self.weights @ m.transpose(1, 3, 0, 2).reshape(len(self.nodes) * 4, -1)
            v = v.reshape(len(v), -1, 3) * px
            x, y = [v[i] for i in self.vertices]
            overlap = ((x.min(0) <= y.max(0)) & (y.min(0) <= x.max(0))).all(1)
            for k in np.flatnonzero(overlap):
                n = contacts(v[self.faces[0], k], v[self.faces[1], k])
                if n:
                    yield start + int(k), n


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
