"""Fit a slimmer stock and articulate the clean crossbowman's open hands.

All lengths below use the body's native pixel units. The skin is changed only
by splitting joint weights. Bind vertices, material and texture stay intact.
"""

import numpy as np
from armfit import unit
from reconstruct_bow import _attribute
from scipy.spatial.transform import Rotation
from stock_hands import SIDES

# X along the palm, Y toward the inside of the grip, flexion in degrees.
# Five gradual bends preserve the shape of the merged fingers on each glove.
KNUCKLES = {
    "Right": (
        (2.852, -0.401, 13.141),
        (3.647, -0.503, 18.828),
        (4.972, -0.618, 22.302),
        (5.712, -0.514, 25.118),
        (6.531, -0.245, 12.040),
    ),
    "Left": (
        (2.867, -0.358, 14.127),
        (3.725, -0.607, 19.051),
        (4.857, -0.654, 20.077),
        (5.805, -0.530, 25.534),
        (6.522, -0.254, 12.066),
    ),
}
RADIUS = {"Right": 0.821, "Left": 0.874}


def palm(a, px, side, sign):
    """Orient the grip from the longest and thinnest axes of each glove."""
    wrist = a.names[side + "Hand"]
    weight = (a.w * (a.j == a.ids.index(wrist))).sum(1)
    ids = np.flatnonzero(weight > 0.5)
    if len(ids) < 3 or side + "Curl1" in a.names:
        raise ValueError(f"{side}: expected an unarticulated hand")
    delta = (a.v - a.transforms()[wrist, :3, 3]) * px
    pca = np.linalg.eigh(np.cov(delta[ids].T))[1]
    forward = pca[:, 2]
    inward = pca[:, 0]
    if forward[1] > 0:
        forward = -forward
    if inward[0] * sign > 0:
        inward = -inward
    frame = np.column_stack([forward, inward, np.cross(forward, inward)])
    local = delta @ frame
    # A previously baked fist is shorter than the last bend. Applying
    # these rotations to it would fold the fingertips into the palm.
    if np.percentile(local[ids, 0], 99) <= KNUCKLES[side][-1][0] + RADIUS[side]:
        raise ValueError(f"{side}: use restore_body first to recover the open glove")
    return local, frame


def finger_weights(side, x):
    """Partition a wrist's existing influence over the finger chain."""
    knots = np.array(KNUCKLES[side])[:, 0]
    falloff = np.clip((x[:, None] - knots) * (0.5 / RADIUS[side]) + 0.5, 0, 1)
    return -np.diff(
        np.column_stack([np.ones(len(x)), falloff, np.zeros(len(x))]), axis=1
    )


def curled(a, px):
    """Closed pose in wrist coordinates for fitting, without changing the bind."""
    v = a.v.copy()
    for side, sign in SIDES:
        q, frame = palm(a, px, side, sign)
        w = finger_weights(side, q[:, 0])
        ids = np.flatnonzero(
            (w[:, 0] < 1)
            & ((a.w * (a.j == a.ids.index(a.names[side + "Hand"]))).sum(1) > 0.5)
        )
        matrices = [np.eye(4)]
        for x, y, angle in KNUCKLES[side]:
            origin = np.array([x, y, 0.0])
            r = Rotation.from_euler("z", angle, degrees=True).as_matrix()
            m = np.eye(4)
            m[:3, :3] = r
            m[:3, 3] = origin - r @ origin
            matrices.append(matrices[-1] @ m)
        points = np.einsum(
            "vi,ijk,vk->vj",
            w[ids],
            np.asarray(matrices)[:, :3, :],
            np.column_stack([q[ids], np.ones(len(ids))]),
        )
        v[ids] += ((points - q[ids]) @ frame.T) / px
    return v


# Two helper joints absorb forearm roll gradually. They are children of the
# elbow so they do not alter the wrist or the grip when the sleeve twists.
RELIEF = (0.42, 0.84)


def sleeve_weights(a, bind, side):
    elbow = bind[a.names[side + "ForeArm"], :3, 3]
    reach = bind[a.names[side + "Hand"], :3, 3] - elbow
    t = (a.v - elbow) @ reach / (reach @ reach)
    factor = np.clip((1.11 - t) / 1.06, 0, 1)
    weights = np.maximum(
        1.0 - np.abs(np.array([0.0, 1.0, 2.0]) - 2 * factor[:, None]), 0.0
    )
    # Where four original influences meet, move the sleeve's mass to one
    # helper instead of dropping a joint that also influences the point.
    full = (a.w > 0).all(1)
    weights[full] = np.eye(3)[weights[full].argmax(1)]
    return weights


def sleeve_tracks(a, bind, poses, side, joints):
    upper = a.names[side + "Arm"]
    elbow = a.names[side + "ForeArm"]
    wrist = a.names[side + "Hand"]
    axis = unit(
        np.linalg.solve(bind[elbow, :3, :3], bind[wrist, :3, 3] - bind[elbow, :3, 3])
    )
    neutral = np.linalg.solve(bind[upper, :3, :3], bind[elbow, :3, :3])
    relative = np.linalg.solve(poses[:, upper, :3, :3], poses[:, elbow, :3, :3])
    q = Rotation.from_matrix(np.linalg.inv(neutral) @ relative).as_quat()
    angle = 2 * np.arctan2(q[:, :3] @ axis, q[:, 3])
    angle = (angle + np.pi) % (2 * np.pi) - np.pi
    for node, factor in zip(joints, RELIEF, strict=True):
        yield node, Rotation.from_rotvec((-angle * factor)[:, None] * axis).as_quat()


def split(w, j, n, first, weights):
    for k in np.flatnonzero(((w * (j == n)).sum(1) > 0) & (weights[:, 0] < 1)):
        base = w[k, j[k] == n].sum()
        new = np.r_[w[k] * (j[k] != n), weights[k] * base]
        ids = np.r_[j[k], n, np.arange(first, first + weights.shape[1] - 1)]
        top = np.argsort(-new)[:4]
        if new[top].sum() < 0.999:
            raise ValueError("Joint split exceeds four skinning influences")
        w[k] = new[top] / new[top].sum()
        j[k] = ids[top]


def rig(a, doc, data, px):
    if any(side + "Curl1" in a.names for side, _ in SIDES):
        raise ValueError("This rig already has finger joints")
    bind = a.transforms()
    skin = doc["skins"][0]
    inverse = list(a.inv)
    nodes = doc["nodes"]
    j = a.j.copy()
    w = a.w.copy()
    fingers = {}
    sleeves = {}
    for side, sign in SIDES:
        q, frame = palm(a, px, side, sign)
        hand = a.names[side + "Hand"]
        n = a.ids.index(hand)
        root = bind[hand]
        wrist = root[:3, 3]
        axis = unit(np.linalg.solve(root[:3, :3], frame[:, 2]))
        parent = hand
        previous = wrist
        first = len(inverse)
        fingers[side] = []
        for i, (x, y, angle) in enumerate(KNUCKLES[side], 1):
            pivot = wrist + frame @ np.array([x, y, 0.0]) / px
            child = len(nodes)
            nodes[parent].setdefault("children", []).append(child)
            nodes.append(
                {
                    "name": f"{side}Curl{i}",
                    "translation": np.linalg.solve(
                        root[:3, :3], pivot - previous
                    ).tolist(),
                }
            )
            t = root.copy()
            t[:3, 3] = pivot
            inverse.append(np.linalg.solve(t, root @ a.inv[n]))
            fingers[side].append((child, np.deg2rad(angle) * axis))
            skin["joints"].append(child)
            parent, previous = child, pivot

        split(w, j, n, first, finger_weights(side, q[:, 0]))
        elbow = a.names[side + "ForeArm"]
        n = a.ids.index(elbow)
        first = len(inverse)
        sleeves[side] = []
        for i in range(len(RELIEF)):
            child = len(nodes)
            nodes[elbow].setdefault("children", []).append(child)
            nodes.append({"name": f"{side}Sleeve{i+1}"})
            skin["joints"].append(child)
            inverse.append(a.inv[n])
            sleeves[side].append(child)
        split(w, j, n, first, sleeve_weights(a, bind, side))

    j[w == 0] = 0
    attr = doc["meshes"][0]["primitives"][0]["attributes"]
    for field, values in (("JOINTS_0", j), ("WEIGHTS_0", w)):
        key = attr[field]
        acc = doc["accessors"][key]
        view = doc["bufferViews"][acc["bufferView"]]
        start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
        if values.nbytes != a.get(key).nbytes or values.dtype != a.get(key).dtype:
            raise ValueError("Unexpected skin attribute layout")
        data[start : start + values.nbytes] = values.tobytes()

    acc = doc["accessors"][skin["inverseBindMatrices"]]
    inv = np.array(inverse, dtype="<f4").transpose(0, 2, 1)
    doc["bufferViews"][acc["bufferView"]] = {
        "buffer": 0,
        "byteOffset": len(data),
        "byteLength": inv.nbytes,
    }
    data.extend(inv.tobytes())
    acc["count"] = len(inv)
    return fingers, sleeves


def bevel(x, y, width, height, cut, start, end):
    """Flat-shaded octagonal prism around the bore axis."""
    if not (0 < cut < min(width, height) and start < end):
        raise ValueError("Invalid bevel dimensions")
    p = np.array(
        [
            [-width + cut, -height],
            [width - cut, -height],
            [width, -height + cut],
            [width, height - cut],
            [width - cut, height],
            [-width + cut, height],
            [-width, height - cut],
            [-width, -height + cut],
        ]
    ) + [x, y]
    a = np.column_stack([p, np.full(8, start)])
    b = np.column_stack([p, np.full(8, end)])
    surfaces = [a[::-1], b]
    for i in range(8):
        surfaces.append(np.array([a[i - 1], a[i], b[i], b[i - 1]]))
    normals = []
    triangles = []
    offset = 0
    for ring in surfaces:
        normal = unit(np.cross(ring[1] - ring[0], ring[2] - ring[0]))
        normals.append(np.tile(normal, (len(ring), 1)))
        triangles.extend(
            (offset, offset + i, offset + i + 1) for i in range(1, len(ring) - 1)
        )
        offset += len(ring)
    return np.vstack(surfaces), np.vstack(normals), np.array(triangles)


def stock_shapes(padding=0.0):
    """Beveled wood, leather cap, paired rails, and forward clamp."""
    return (
        (0, 0.26, 0.79 + padding, 0.925 + padding / 2, 0.22, -7.98, 15.4),
        (0, 0.26, 0.85 + 2 * padding, 0.96 + 2 * padding, 0.28, -8.2, -6.8),
        (-0.46, 1.245, 0.19, 0.09, 0.04, -6.95, 13.72),
        (0.46, 1.245, 0.19, 0.09, 0.04, -6.95, 13.72),
        (0, 0.26, 0.89, 0.99, 0.20, 13.84, 15.48),
    )


def weapon(a, px, padding=0.0):
    """Keep the bow limbs and stirrup. Rebuild the wood around both grips."""
    pr = a.a.meshes[a.nodes[a.names["Crossbow"]].mesh].primitives[0]
    v = a.get(pr.attributes.POSITION)
    color = a.get(pr.attributes.COLOR_0)
    normal = a.get(pr.attributes.NORMAL)
    idx = a.get(pr.indices).reshape(-1, 3)
    # This bank has separate boxes for wood, rail and leather followed by
    # limbs, deactivated static strings, and the forward stirrup.
    boxes = idx < 24
    if (
        len(v) != 530
        or boxes.all(1).sum() != 36
        or (boxes.any(1) != boxes.all(1)).any()
    ):
        raise ValueError("Unexpected crossbow topology")
    kept = idx[~boxes.any(1)]
    active = np.unique(kept)
    pos = [v[active] * px]
    normals = [normal[active]]
    colors = [color[active]]
    faces = [np.searchsorted(active, kept)]

    def add(tint, *dimensions):
        points, n, tri = bevel(*dimensions)
        faces.append(tri + sum(map(len, pos)))
        pos.append(points)
        normals.append(n)
        colors.append(np.tile(tint, (len(points), 1)))

    wood, rail, leather = color[[0, 8, 16]]
    metal = color[-1]
    # The butt sits in the crook of the elbow. The rail clears the loaded
    # bolt and the moving string, whose centre is 1.53 px above the bore.
    for tint, shape in zip(
        (wood, leather, rail, rail, metal), stock_shapes(padding), strict=True
    ):
        add(tint, *shape)
    return np.vstack(pos) / px, np.vstack(normals), np.vstack(colors), np.vstack(faces)


def replace_weapon(a, doc, data, px):
    v, n, c, f = weapon(a, px)
    pr = doc["meshes"][a.nodes[a.names["Crossbow"]].mesh]["primitives"][0]
    for key, values in (("POSITION", v), ("NORMAL", n), ("COLOR_0", c)):
        pr["attributes"][key] = _attribute(doc, data, values)
    pr["indices"] = _attribute(doc, data, f.ravel(), True)
