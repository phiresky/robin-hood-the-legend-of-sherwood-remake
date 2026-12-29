"""Calibrated finger and thumb skinning for the clean Guard A and B bodies."""

from dataclasses import dataclass

import numpy as np
from scipy.sparse import coo_matrix, diags, eye
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.sparse.linalg import spsolve
from scipy.spatial.transform import Rotation


@dataclass(frozen=True)
class Layout:
    """Measurements in native pixel units in a mirrored wrist coordinate system."""

    # Pivot x/y and full bend in radians. Three for the fingers, two for the thumb.
    pivots: tuple
    # Distance below the wrist where each bend starts to take effect, and fade width.
    centers: tuple
    widths: tuple
    # Shaft center between the fingertips and opposing thumb.
    grasp: tuple
    # Normalize wrist-to-tip distances for shorter hand meshes during
    # thumb segmentation only. Pivots and blend widths use actual distances.
    thumb_scale: float = 1.0


# Fitted once per restored hand. The fit penalizes edge stretch at half and full
# curl, and surface penetration of the shaft at vertices, edges and face centers.
# Uniform variants use the same positions and skin weights as their base guards.
LAYOUTS = {
    ("Guard A", "Right"): Layout(
        (
            (-1.205704, -3.842206, 0.83073),
            (-1.743503, -4.640527, 0.441609),
            (-1.669024, -5.669534, 0.553625),
            (-0.458067, -2.93039, 0.563234),
            (0.296501, -4.511041, -0.301659),
        ),
        (3.715644, 5.517292, 6.431927, 2.739101, 3.666463),
        (2.06, 0.863783, 0.911268, 1.96, 1.205808),
        (-0.13796, -3.823011, 0.95),
    ),
    ("Guard A", "Left"): Layout(
        (
            (-1.402133, -3.680333, 0.777279),
            (-1.998447, -4.643283, 0.426225),
            (-1.800234, -5.57, 0.623858),
            (-0.622318, -2.834431, 0.55962),
            (0.298548, -4.691632, -0.510557),
        ),
        (3.602511, 5.423918, 6.318676, 2.52737, 3.727055),
        (2.06, 0.763074, 0.942133, 1.846075, 1.015281),
        (-0.311362, -3.757599, 0.95),
    ),
    ("Guard B", "Right"): Layout(
        (
            (-1.096102, -3.957942, 0.708577),
            (-1.626131, -4.58, 0.536838),
            (-1.348962, -5.57, 0.38715),
            (-0.577179, -2.804263, 0.733547),
            (-0.003758, -4.82, -0.549745),
        ),
        (3.800258, 5.484069, 6.497444, 2.840696, 3.786135),
        (2.06, 1.242631, 0.737348, 1.96, 1.095607),
        (-0.089492, -3.866768, 0.95),
    ),
    ("Guard B", "Left"): Layout(
        (
            (-1.320821, -4.062572, 0.72397),
            (-1.878296, -4.58, 0.541501),
            (-1.857105, -5.57, 0.31681),
            (-0.780392, -2.923325, 0.785411),
            (-0.132421, -4.82, -0.633131),
        ),
        (3.894207, 5.590589, 6.583962, 2.635387, 3.961195),
        (2.06, 1.297226, 0.512823, 1.96, 1.118573),
        (-0.332748, -3.95902, 0.95),
    ),
}


def palm_frame(side):
    sign = {"Right": 1, "Left": -1}[side]
    return Rotation.from_rotvec([0, sign * 0.37, 0]).as_matrix() @ np.diag([sign, 1, 1])


def surface_graph(local, faces, *, smoothing=False):
    """Use edge lengths for geodesic distance or inverse squares for diffusion."""
    edges = np.column_stack([faces.ravel(), np.roll(faces, 1, axis=1).ravel()])
    edges = np.unique(np.sort(edges, axis=1), axis=0)
    lengths = np.linalg.norm(local[edges[:, 1]] - local[edges[:, 0]], axis=1)
    if smoothing:
        lengths = 1 / (lengths**2 + 0.005)
    graph = coo_matrix((lengths, edges.T), shape=(len(local), len(local))).tocsr()
    return graph + graph.T


def thumb_weight(local, faces):
    """Distinguish the thumb from nearby fingers by distance along the surface."""
    x, y, _ = local.T
    graph = surface_graph(local, faces)

    # Below the webbing, the thumb is the substantial connected component
    # furthest along positive X. Ignore tiny stray tips when choosing its seed.
    tips = np.flatnonzero(y < -3.64)
    count, labels = connected_components(graph[tips][:, tips], directed=False)
    groups = [tips[labels == i] for i in range(count) if (labels == i).sum() > 15]
    if len(groups) < 2:
        raise ValueError("Expected distinct thumb and finger regions on the guard hand")
    thumb = max(groups, key=lambda group: x[group].mean())
    fingers = np.setdiff1d(tips, thumb)
    dt = dijkstra(graph, directed=False, indices=thumb, min_only=True)
    df = dijkstra(graph, directed=False, indices=fingers, min_only=True)
    if not np.isfinite(np.minimum(dt, df)[y < -1.6]).all():
        raise ValueError("Disconnected hand mesh")
    weight = np.zeros(len(local))
    use = y < -1.6
    weight[use] = np.clip(0.5 + (df[use] - dt[use]) / 1.65, 0, 1)
    return weight


def influences(layout, local, faces):
    points = local
    if layout.thumb_scale != 1.0:
        points = local * [1.0, layout.thumb_scale, 1.0]
    thumb = thumb_weight(points, faces)[:, None]
    cumulative = np.clip(
        (-local[:, 1, None] - layout.centers) / layout.widths + 0.5, 0, 1
    )
    fingers = cumulative[:, :3] * (1 - thumb)
    opposing = cumulative[:, 3:] * thumb
    mix = np.column_stack(
        [
            1 - fingers[:, 0] - opposing[:, 0],
            -np.diff(fingers, axis=1),
            fingers[:, 2],
            opposing[:, 0] - opposing[:, 1],
            opposing[:, 1],
        ]
    )
    if not np.isfinite(mix).all() or mix.min() < -1e-8:
        raise ValueError("Invalid hand weights")
    return mix.clip(min=0)


def reskin(actor, joints, weights, layout, local, ids):
    """Redistribute only the existing hand influence. Keep the bracer attached."""
    current = np.isin(actor.j, ids)
    total = (actor.w * current).sum(1)
    mask = (total > 0.2) & (local[:, 1] < 0.15)
    triangles = actor.faces[mask[actor.faces].all(1)]
    use = np.unique(triangles)

    # Join coincident vertices at UV seams before measuring surface distances.
    welded, mapping = np.unique(local[use].round(5), axis=0, return_inverse=True)
    mapping = mapping.ravel()
    faces = mapping[np.searchsorted(use, triangles)]
    split = influences(layout, welded, faces)[mapping] * total[use, None]
    all_weights = np.column_stack([actor.w[use] * ~current[use], split])
    bones = np.column_stack([actor.j[use], np.tile(ids, (len(use), 1))])
    top = np.argsort(-all_weights, axis=1)[:, :4]
    new = np.take_along_axis(all_weights, top, axis=1)
    weights[use] = new / new.sum(1, keepdims=True)
    joints[use] = np.where(new > 0, np.take_along_axis(bones, top, axis=1), 0)


@dataclass(frozen=True)
class Rig:
    bends: list
    # The hand's inherited scale affects the exported marker translation.
    # Use an orthonormal basis for the same offset in native pixels during IK.
    center: np.ndarray
    marker: np.ndarray
    axis: np.ndarray


def smooth_sleeves(actor, bind, xyz, px, joints, weights):
    """Suppress isolated hip and back influences on the bent sleeves.

    Smooth the rig weights along the mesh, joining UV seams first. The narrow
    armpit separates the sleeve from the nearby waist in the surface graph.
    A spatial blur would smear weights between those two layers.
    """

    points, first, mapping = np.unique(
        (xyz * px).round(4), axis=0, return_index=True, return_inverse=True
    )
    mapping = mapping.ravel()
    faces = mapping[actor.faces]
    graph = surface_graph(points, faces, smoothing=True)
    laplacian = diags(np.asarray(graph.sum(1)).ravel()) - graph

    source = np.zeros((len(points), len(actor.ids)))
    np.add.at(source, (np.arange(len(points))[:, None], actor.j[first]), actor.w[first])
    result = source.copy()
    affected = np.zeros(len(points), bool)
    y = points[:, 1]
    names = [actor.nodes[i].name for i in actor.ids]
    spine = names.index("Spine02")
    for side, sign in (("Right", -1), ("Left", 1)):
        shoulder, upper, fore, hand = [
            names.index(side + s) for s in ("Shoulder", "Arm", "ForeArm", "Hand")
        ]
        total = source[:, upper] + source[:, fore]
        high = bind[actor.ids[upper], 1, 3] * px + 2
        low = bind[actor.ids[hand], 1, 3] * px + 0.9
        ids = np.flatnonzero(
            (sign * points[:, 0] > 0)
            & (total > 0.07)
            & (source[:, hand] < 0.15)
            & (y > low)
            & (y < high)
        )
        if not len(ids):
            raise ValueError(f"No {side} sleeve vertices")
        # Solve the screened Laplacian with the surrounding weights fixed.
        system = eye(len(ids)) + 0.8 * laplacian[ids][:, ids]
        old = source[ids]
        smoothed = old - 0.8 * spsolve(system, laplacian[ids] @ source)

        # Combine torso influences through the armpit. Otherwise
        # tiny changes in the fourth strongest influence create sharp seams.
        compact = np.zeros_like(smoothed)
        sleeve = (upper, fore, hand, shoulder)
        compact[:, sleeve] = smoothed[:, sleeve]
        compact[:, spine] = (1 - compact.sum(1)).clip(min=0)
        t = np.clip((total[ids] - 0.14) / 0.41, 0, 1)
        smoothed += (t * t * (3 - 2 * t))[:, None] * (compact - smoothed)
        amount = (
            np.clip((total[ids] - 0.07) / 0.32, 0, 1)
            * np.clip((high - y[ids]) / 2, 0, 1)
            * np.clip((y[ids] - low) / 1.8, 0, 1)
        )
        result[ids] = old + amount[:, None] * (smoothed - old)
        affected[ids] = True
    use = affected[mapping]
    dense = result[mapping[use]]
    top = np.argsort(-dense, axis=1)[:, :4]
    new = np.take_along_axis(dense, top, axis=1).clip(min=0)
    weights[use] = new / new.sum(1, keepdims=True)
    joints[use] = np.where(new > 0, top, 0)


def rig(actor, doc, data, bank, px, *, layouts=LAYOUTS):
    skin = doc["skins"][0]
    nodes = doc["nodes"]
    attributes = doc["meshes"][0]["primitives"][0]["attributes"]
    joints = actor.j.copy()
    weights = actor.get(attributes["WEIGHTS_0"]).copy()
    if (
        weights.dtype != np.float32
        or len(actor.ids) + 4 > np.iinfo(joints.dtype).max + 1
    ):
        raise ValueError("Unsupported guard skin attributes")
    inverse = list(actor.inv)
    bind = actor.transforms()
    xyz = actor.skin(bind)
    if bank in ("Guard A", "Guard B", "Archer"):
        smooth_sleeves(actor, bind, xyz, px, joints, weights)
    rigs = {}
    for side in ("Right", "Left"):
        if side + "CurlThumb1" in actor.names:
            raise ValueError("Guard hand has already been updated")
        layout = layouts[bank, side]
        hand = actor.names[side + "Hand"]
        first = actor.ids.index(hand)
        root = bind[hand]
        wrist = root[:3, 3]
        frame = palm_frame(side)
        local = np.linalg.solve(root[:3, :3], frame)
        axis = local[:, 2] / np.linalg.norm(local[:, 2])
        sign = 1 if side == "Right" else -1
        bends = []
        ids = [first]
        for i, (x, y, angle) in enumerate(layout.pivots):
            if i in (0, 3):
                parent, previous = hand, wrist
            if i < 3:
                child = actor.names[side + "Curl" + str(i + 1)]
                if child not in nodes[parent]["children"]:
                    raise ValueError("Unexpected finger hierarchy")
                idx = actor.ids.index(child)
            else:
                child = len(nodes)
                nodes.append({"name": side + "CurlThumb" + str(i - 2)})
                nodes[parent].setdefault("children", []).append(child)
                idx = len(inverse)
                inverse.append(None)
                skin["joints"].append(child)
            pivot = wrist + frame @ np.array([x, y, 0.0]) / px
            nodes[child]["translation"] = np.linalg.solve(
                root[:3, :3], pivot - previous
            ).tolist()
            at_pivot = root.copy()
            at_pivot[:3, 3] = pivot
            inverse[idx] = np.linalg.solve(at_pivot, root @ actor.inv[first])
            ids.append(idx)
            bends.append((child, sign * angle * axis))
            parent, previous = child, pivot

        reskin(actor, joints, weights, layout, (xyz - wrist) @ frame * px, ids)
        center = (local / np.linalg.norm(local, axis=0)) @ layout.grasp
        rigs[side] = Rig(bends, center, local @ layout.grasp / px, axis)
    for name, array in (("JOINTS_0", joints), ("WEIGHTS_0", weights)):
        acc = doc["accessors"][attributes[name]]
        view = doc["bufferViews"][acc["bufferView"]]
        if (
            acc.get("byteOffset", 0)
            or view.get("byteStride")
            or array.nbytes != view["byteLength"]
        ):
            raise ValueError("Expected a packed skin attribute")
        start = view.get("byteOffset", 0)
        data[start : start + array.nbytes] = array.tobytes()
    acc = doc["accessors"][skin["inverseBindMatrices"]]
    matrices = np.array(inverse, dtype="<f4").transpose(0, 2, 1)
    doc["bufferViews"][acc["bufferView"]] = {
        "buffer": 0,
        "byteOffset": len(data),
        "byteLength": matrices.nbytes,
    }
    data.extend(matrices.tobytes())
    acc["count"] = len(matrices)
    return rigs
