"""Check stowed limbs and cords against the exported body, quiver and staff."""

import argparse
from pathlib import Path

import numpy as np

from carryfit import subset
from forest_sling import ACTIONS, DEPTH, HALF, STRINGS, quiver
from halberd import prop_scale
from hand_intersections import crosses
from repair_cast import tracks_for
from stock_playback import sample_tracks, world_matrices


def intersects(vertices, faces, axes, points, candidates):
    """Cull triangles in prop coordinates, then test edges in both directions."""
    bounds = vertices @ axes
    for axis in (0, 2, 1):
        p = points @ axes[:, axis]
        side = (p < bounds[:, axis].min()).astype(np.int8) - (
            p > bounds[:, axis].max()
        ).astype(np.int8)
        i, j, k = candidates.T
        candidates = candidates[abs(side[i] + side[j] + side[k]) < 3]
        if not len(candidates):
            return False
    a, b = vertices[faces], points[candidates]
    lo, hi = a.min(1), a.max(1)
    left, right = b.min(1), b.max(1)
    near = (lo[:, 0, None] <= right[:, 0]) & (hi[:, 0, None] >= left[:, 0])
    for axis in (1, 2):
        near &= (lo[:, axis, None] <= right[:, axis]) & (
            hi[:, axis, None] >= left[:, axis]
        )
    i, j = np.nonzero(near)
    return crosses(a[i], b[j]).any() or crosses(b[j], a[i]).any()


def prop(a, w, name, px):
    i = a.names[name]
    m = w[i]
    if a.nodes[i].mesh is None:
        # A flexible prop has a stationary mesh driven by the animated grip
        # and its child joints. Test its actual swept surface in every pose.
        meshes = [
            node.mesh
            for node in a.nodes
            if node.skin == 0 and (node.extras or {}).get("propJoint") == name
        ]
        if len(meshes) != 1:
            raise ValueError(f"Expected one mesh for {name}")
        (p,) = a.a.meshes[meshes[0]].primitives
        at = p.attributes
        bones = w[a.ids] @ a.inv
        weights = a.get(at.WEIGHTS_0).astype(float)
        weights /= weights.sum(1, keepdims=True)
        transforms = np.einsum("vijk,vi->vjk", bones[a.get(at.JOINTS_0), :3], weights)
        v = np.einsum("vjk,vk->vj", transforms[:, :, :3], a.get(at.POSITION))
        return (v + transforms[:, :, 3]) * px, a.get(p.indices).reshape(-1, 3)
    p = a.a.meshes[a.nodes[i].mesh].primitives[0]
    v = (a.get(p.attributes.POSITION) @ m[:3, :3].T + m[:3, 3]) * px
    return v, a.get(p.indices).reshape(-1, 3)


def check_pose(a, w, px):
    bow = w[a.names["Bow"]]
    limbs = bow[:3, :3]
    if np.any(np.linalg.norm(limbs, axis=0) < 1e-6):
        raise ValueError("Missing stowed bow")
    basis = limbs / np.linalg.norm(limbs, axis=0)
    joins = []
    for sign, node in STRINGS:
        m = w[a.names[node]]
        tip = bow[:3, 3] * px + basis @ [0, sign * HALF, -DEPTH]
        if np.linalg.norm(tip - m[:3, 3] * px) > 0.01:
            raise ValueError(f"{node} detached from tip")
        joins.append(m[:3, 3] * px + 63 * m[:3, 1])
    if np.linalg.norm(joins[0] - joins[1]) > 0.01:
        raise ValueError("Disconnected halves of bowstring")
    obstacles = {
        "body": (a.skin(w) * px, a.faces),
        "quiver": quiver(a, w, px),
        "staff": prop(a, w, "Staff", px),
    }
    for name in ("Bow", "Top string", "Bottom string"):
        vertices, faces = prop(a, w, name, px)
        axes = w[a.names[name], :3, :3]
        for label, (points, candidates) in obstacles.items():
            if intersects(vertices, faces, axes, points, candidates):
                raise ValueError(f"{name} intersects {label}")


def check(src, samples=1):
    if samples < 1:
        raise ValueError("Expected at least one sample")
    a, _ = subset(src, tuple(ACTIONS))
    px = prop_scale(a, src.stem)
    clips = {c.name: c for c in a.a.animations}
    count = 0
    for name in sorted(ACTIONS):
        c = clips[name]
        tr = sample_tracks(a, c, tracks_for(a, c), samples)
        for k, w in enumerate(world_matrices(a, tr)[:-1]):
            try:
                check_pose(a, w, px)
            except ValueError as exc:
                raise ValueError(f"{name} sample {k}: {exc}") from exc
            count += 1
    return count


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("--samples", type=int, default=1)
    print(check(**vars(p.parse_args())), "poses checked")
