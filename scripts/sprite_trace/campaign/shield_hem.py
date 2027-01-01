"""Close a pocket inside Soldier A's tunic and keep the skin continuous at seams."""

import argparse
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra
from scripts.third_person.actors import variant_names

from carryfit import subset
from forest_draw import pack
from halberd import prop_scale
from prop_normals import append

# The folded surface is hidden between the outer and inner layers at the
# back of the tunic. Six edge rings around the crossing reach a simple rim.
FOLD = [16053, 27147, 29632, 27299, 2835, 7073]
# Continue the two UV islands to their shared edge. The seam uses different
# corner attributes on either side while the positions and weights coincide.
LINING = np.array(
    [
        [14256, 29997, 2386],
        [801, 4562, 12233],
        [2386, 801, 12233],
        [2386, 12233, 28212],
        [14256, 2386, 28212],
        [28213, 3258, 19944],
        [28213, 19944, 18035],
        [18035, 28947, 14257],
        [28213, 18035, 14257],
    ]
)
# Opposing folds that touch as the two thighs rotate independently.
CREASES = [
    [26891, 23318, 6119, 433, 2863, 6548],
    [29390, 21649, 16336, 8918, 6120, 18921],
    [8329, 9800, 19399, 6650, 11309, 12477],
]
CENTER = [-0.22, 27.47, -5.05]


def close_cuff(actor, joints, weights):
    """Keep the two UV copies at the left wrist together when the palm curls."""
    cuff = [27354, 27355]
    split = np.zeros((2, len(actor.ids)))
    np.add.at(split, (np.arange(2)[:, None], actor.j[cuff]), actor.w[cuff])
    bones = np.flatnonzero(split.max(0) > 0)
    if (
        not np.array_equal(actor.v[cuff[0]], actor.v[cuff[1]])
        or {actor.nodes[actor.ids[j]].name for j in bones}
        != {"LeftHand", "LeftForeArm", "LeftCurlPalm"}
        or abs(split[0] - split[1]).max() > 0.004
    ):
        raise ValueError("Unexpected split at the shield hand")
    joints[cuff] = [*bones, 0]
    weights[cuff] = [*split[:, bones].mean(0), 0.0]


def edges(faces):
    return np.vstack([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])


def check_surface(faces):
    """Check that every directed edge has exactly one reverse edge."""
    e = edges(faces)
    if np.any(e[:, 0] == e[:, 1]) or len(np.unique(e, axis=0)) != len(e):
        raise ValueError("Degenerate or duplicate edge")
    if np.any(np.unique(np.sort(e, axis=1), axis=0, return_counts=True)[1] != 2):
        raise ValueError("Open or nonmanifold seam")


def sew(actor, weld):
    if len(actor.v) != 34027 or len(actor.faces) != 59626:
        raise ValueError("Expected the untrimmed Soldier A body")
    t = weld[actor.faces]
    active = weld[FOLD]
    for _ in range(6):
        active = np.unique(t[np.isin(t, active).any(1)])
    cut = np.isin(t, active).any(1)
    if len(active) != 96 or cut.sum() != 225:
        raise ValueError("Unexpected topology inside the tunic")
    faces = np.vstack([actor.faces[~cut], LINING])
    check_surface(weld[faces])
    return faces


def neighborhood(points, faces):
    keep = np.linalg.norm(points - CENTER, axis=1) < 3.0
    return np.unique(faces[keep[faces].any(1)])


def blend(points, triangles, creases, weights):
    """Fit a smooth field in bind space, fading to the old weights along the mesh."""
    e = np.unique(edges(triangles), axis=0)
    lengths = np.linalg.norm(points[e[:, 0]] - points[e[:, 1]], axis=1)
    g = csr_matrix((lengths, e.T), shape=(len(points),) * 2)
    distance = dijkstra(g, indices=creases.ravel(), min_only=True)
    mask = distance < 0.85
    # Linear regression preserves a linear gradient across a sparsely
    # subdivided triangle. Bound the changes to the three short creases.
    a = points.astype(float)
    design = np.column_stack([a, np.ones(len(a))])
    d2 = ((a[mask, None] - a[None]) ** 2).sum(axis=-1)
    influence = np.exp(-d2 / (2 * 0.315**2))
    t = (design[None] * influence[:, :, None]).transpose(0, 2, 1)
    coefficient = np.linalg.solve(t @ design + np.eye(4) * 1.0e-9, t @ weights)
    fit = np.maximum(np.einsum("ni,nij->nj", design[mask], coefficient), 0.0)
    fit /= fit.sum(1, keepdims=True)
    u = np.clip((distance[mask] - 0.36) / (0.85 - 0.36), 0, 1)
    result = weights.copy()
    result[mask] += (fit - weights[mask]) * (1.0 - u * u * (3.0 - 2.0 * u))[:, None]
    return result


def reweight(actor, px, faces, weld):
    points = actor.v * px
    ids = neighborhood(points, faces)
    # Include every copy of a boundary vertex when finding near faces.
    ids = np.flatnonzero(np.isin(weld, weld[ids]))
    _, sel, inv = np.unique(points[ids], axis=0, return_index=True, return_inverse=True)
    local = np.full(len(points), -1)
    local[ids] = inv
    tris = local[faces]
    tris = tris[(tris >= 0).all(1)]
    seeds = local[CREASES]
    if np.any(seeds < 0):
        raise ValueError("The creases are outside the hem")
    joints = actor.j.copy()
    weights = actor.get(actor.a.meshes[0].primitives[0].attributes.WEIGHTS_0).copy()
    old = np.zeros((len(ids), len(actor.ids)))
    np.add.at(old, (np.arange(len(ids))[:, None], joints[ids]), actor.w[ids])
    if not np.allclose(old, old[sel][inv], rtol=0, atol=1.0e-7):
        raise ValueError("Mismatched skin weights along a seam")
    bones = np.flatnonzero(old.max(0) > 0)
    expected = {"Hips", "Spine02", "LeftUpLeg", "RightUpLeg"}
    if {actor.nodes[actor.ids[j]].name for j in bones} != expected:
        raise ValueError("Unexpected joints on the hem")
    source = old[sel][:, bones]
    new = blend(points[ids[sel]], tris, seeds, source)
    use = np.max(abs(new - source), axis=1) > 1.0e-7
    if use.sum() != 57 or np.max(abs(new - source)) > 0.029:
        raise ValueError("Unexpected extent of the hem correction")
    rows = ids[use[inv]]
    values = new[inv[use[inv]]]
    order = np.argsort(-values, axis=1)
    weights[rows] = np.take_along_axis(values, order, axis=1)
    joints[rows] = np.where(weights[rows] > 0, bones[order], 0)
    return joints, weights


def build(src, dst):
    if dst.resolve() == src.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the full source bank intact")
    actor, doc = subset(src, ())
    if variant_names(doc, "Soldier A") != [f"Soldier A{i:02}" for i in range(6)]:
        raise ValueError("Expected the six shield uniforms")
    weld = np.unique(actor.v, axis=0, return_inverse=True)[1]
    faces = sew(actor, weld)
    joints, weights = reweight(actor, prop_scale(actor, "Soldier A00"), faces, weld)
    close_cuff(actor, joints, weights)
    used, compact = np.unique(faces.ravel(), return_inverse=True)
    part = doc["meshes"][0]["primitives"][0]
    data = bytearray(actor.data)
    updated = {"JOINTS_0": joints, "WEIGHTS_0": weights}
    for attr, index in part["attributes"].items():
        values = updated[attr] if attr in updated else actor.get(index)
        part["attributes"][attr] = append(doc, data, index, values[used])
    index = part["indices"]
    part["indices"] = append(
        doc, data, index, compact.astype(actor.get(index).dtype).reshape(-1, 1)
    )
    pack(doc, data, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
