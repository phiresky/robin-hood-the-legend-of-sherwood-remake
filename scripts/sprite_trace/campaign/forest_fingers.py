"""Fit RobinTown's open hands to the restored forest actor.

Keep the existing grasp markers and palm rotations. The two long-finger
chains and opposing thumb curl around the marker in the palm's local frame.
"""

import argparse
import hashlib
import json
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.sparse.csgraph import dijkstra
from scipy.spatial.transform import Rotation

import wrist_atlas
from carryfit import subset
from cast_export import export
from guard_restore_hand import palm_frame
from repair_cast import append_track, save, validate
from wrist_join import Surface, contour, join, smoothstep

FIT = json.loads(Path(__file__).with_name("forest_hand_fit.json").read_text())
FOREST = "c7ac4d4a34cf798be6af2e4b93a78e5b843a878db342c9c26b7bdbfc7ed7eca4"
TOWN = "bd8d03faa9fa63704cd15796fa5459381eeae86f2a71dc71f4c607aaeca6f31c"
CHAINS = (
    "Index1",
    "Index2",
    "Index3",
    "Little1",
    "Little2",
    "Little3",
    "Thumb1",
    "Thumb2",
)
PARENTS = (0, 1, 2, 0, 4, 5, 0, 7)


def check_mesh(a, expected):
    # The roll phase is relative to the first crossed triangle in mesh order.
    content = a.v.astype("<f4").tobytes() + a.faces.astype("<i4").tobytes()
    if hashlib.sha256(content).hexdigest() != expected:
        raise ValueError(
            "This wrist fit requires the restored forest and town meshes in their calibrated order"
        )


def unit(v):
    lengths = np.linalg.norm(v, axis=-1, keepdims=True)
    if np.any(lengths < 1.0e-10):
        raise ValueError("Degenerate surface frame")
    return v / lengths


def wrist(actor, side):
    b = actor.transforms()
    origin = b[actor.names[side + "Hand"], :3, 3]
    basis = palm_frame(side)
    y = unit((b[actor.names[side + "ForeArm"], :3, 3] - origin) @ basis)
    x = unit(np.cross(y, [0.0, 0.0, 1.0]))
    return origin, basis, np.column_stack([x, y, np.cross(x, y)])


def hand_patch(actor, side):
    origin, basis, axis = wrist(actor, side)
    points = (actor.v - origin) @ basis * 100
    local = points @ axis
    near = (np.linalg.norm(local[:, [0, 2]], axis=1) < 15.7) & (
        np.abs(local[:, 1]) < 28
    )
    distal = np.where(near, -local[:, 1], -100.0)
    keep = distal[actor.faces].mean(1) > -0.75
    ids, faces = np.unique(actor.faces[keep], return_inverse=True)
    return ids, points[ids], faces.reshape(-1, 3)


def finger_weights(actor, side, ids, points, faces):
    """Use distances on the surface to separate the thumb from nearby fingers."""
    patch = Surface.weld(points, faces)
    tips = np.asarray(FIT[side]["fingertips"])
    nearest = np.linalg.norm(patch.points[None] - tips[:, None], axis=2).argmin(1)
    dist = dijkstra(patch.graph, directed=False, indices=nearest)
    thumb = np.clip(0.5 + (dist[1:].min(0) - dist[0]) * 0.25, 0.0, 1.0)[patch.slots]
    joints = [actor.ids.index(actor.names[side + "CurlThumb" + k]) for k in ("1", "2")]
    initial = (actor.w[ids] * np.isin(actor.j[ids], joints)).sum(1)
    y = -points[:, 1]
    thumb = np.maximum(
        thumb * np.clip((y - 0.1) / 3.0, 0, 1), np.minimum(1, initial * 1.6)
    )
    pivots = [5.75, 9.42, 11.65, 2.61, 5.4]
    widths = [3.9, 3.8, 3.6, 4.2, 3.65]
    step = np.clip((y[:, None] - pivots) / widths + 0.5, 0.0, 1.0)
    a, b, c = (step[:, :3] * (1 - thumb[:, None])).T
    f, g = (step[:, 3:] * thumb[:, None]).T
    fingers = np.column_stack([a - b, b - c, c])
    little = smoothstep((6.4 - points[:, 2]) / 5.35)[:, None]
    return np.column_stack(
        [1 - a - f, fingers * (1 - little), fingers * little, f - g, g]
    )


def influence(body, idx):
    return (body["WEIGHTS_0"] * (body["JOINTS_0"] == idx)).sum(1)


def reduce_skin(points, weights, side):
    """Fit the four glTF slots to trajectories through a full finger curl.

    A vertex between finger groups can have six influences. Keeping just the
    four largest moves some fingertips by over 2 mm. Try the small set of
    available four-joint combinations and solve with unit total weight.
    """
    regular, split = 0.03, 0.012
    ids = np.flatnonzero((weights > 1.0e-7).sum(1) > 4)
    if np.any(weights[ids, 9] > 1.0e-7):
        raise ValueError("Too many wrist influences")
    fit = FIT[side]
    axes = np.asarray(fit["handAxes"])
    centers = np.asarray(fit["pivots"])
    points = points[ids]
    samples = []
    for amount, spread in [
        (0.32, 0.0),
        (0.67, split),
        (0.8, -split),
        (1.0, 0.0),
        (1.45, 0.0),
    ]:
        angles = np.deg2rad(fit["bendDegrees"]) * amount
        angles[:3, 2] += spread
        rotations = axes @ Rotation.from_rotvec(angles).as_matrix() @ axes.T
        A = [np.eye(3)]
        t = [np.zeros(3)]
        for R, P, k in zip(rotations, centers, PARENTS, strict=True):
            A.append(A[k] @ R)
            t.append(t[k] + (A[k] - A[-1]) @ P)
        samples.append(np.einsum("kij,nj->nki", A, points) + t)
    reg = np.broadcast_to(np.eye(9) * regular, (len(ids), 9, 9))
    M = np.concatenate([*samples, reg], axis=2)
    result = weights.copy()
    for i, idx in enumerate(ids):
        row = weights[idx, :9]
        goal = row @ M[i]
        best = np.inf
        for keys in combinations(np.flatnonzero(row > 1.0e-7), 4):
            q = M[i, list(keys)]
            rest = np.linalg.lstsq((q[:3] - q[3]).T, goal - q[3], rcond=None)[0]
            x = np.r_[rest, 1.0 - rest.sum()]
            if min(x) < 0:
                continue
            loss = np.linalg.norm(x @ q - goal)
            if loss < best:
                best = loss
                result[idx] = 0.0
                result[idx, list(keys)] = x
        if not np.isfinite(best):
            raise ValueError(f"No nonnegative skin solution for hand vertex {idx}")
    return result


def pack(weights, indices):
    """Order large influences first and discard numerical residue."""
    if weights.min() < -1e-6 or not np.allclose(weights.sum(1), 1):
        raise ValueError("Invalid skin weights")
    order = np.argsort(-weights, axis=1, kind="stable")[:, :4]
    values = np.take_along_axis(weights, order, axis=1)
    values[values < 1.0e-7] = 0
    values /= values.sum(1, keepdims=True)
    joints = np.asarray(indices)[order]
    joints[values == 0] = 0
    return joints, values


def tangent_frame(normals, tangents):
    t = tangents[:, :3]
    direction = t - (normals * t).sum(1)[:, None] * normals
    return np.column_stack([unit(direction), np.where(tangents[:, 3] >= 0, 1.0, -1.0)])


def cuff_patch(body, upper, positions, arm, palm):
    """Keep retained rows verbatim. Give UV duplicates identical skinning."""
    n = len(upper.retained)
    which = upper.stations() - n
    alpha = influence(body, palm)
    source = alpha + influence(body, arm)
    if not np.allclose(source[upper.corners], 1):
        raise ValueError("Unexpected joint at the bracer")
    result = {k: upper.interpolate(v) for k, v in body.items()}
    seam = upper.interpolate(alpha)[n:][which]
    result["POSITION"][n:] = positions[upper.border]
    result["JOINTS_0"][n:] = [palm, arm, 0, 0]
    result["WEIGHTS_0"][n:] = np.column_stack(
        [seam, 1.0 - seam, np.zeros((len(seam), 2))]
    )[upper.border]
    normals = unit(result["NORMAL"][n:][which])
    result["NORMAL"][n:] = normals[upper.border]
    result["TANGENT"][n:] = tangent_frame(result["NORMAL"][n:], result["TANGENT"][n:])
    return result


def wrist_weights(surface, ring, distances, seam, pose):
    """Match the forearm weights on the seam and fade into the palm."""
    radius = np.linalg.norm(surface.points[:, None] - surface.points[ring], axis=2)
    weights = 1.0 / np.maximum(0.05, radius) ** 2
    fade = 1.0 - smoothstep(distances / 3.0)
    arm = (weights @ seam) / weights.sum(1) * fade
    arm[ring] = seam
    pose[:, 1:] *= 1.0 - fade[:, None]
    pose[:, 0] = 1.0 - pose[:, 1:].sum(1)
    return np.column_stack([pose * (1 - arm[:, None]), arm])


def surface_normals(points, faces):
    p, q, r = points[faces].transpose(1, 0, 2)
    cross = np.cross(q - p, r - p)
    normals = np.zeros_like(points, dtype=float)
    for i in range(3):
        np.add.at(normals, faces[:, i], cross)
    return unit(normals)


def attach(actor, donor, side, body, faces, chains):
    fit = FIT[side]
    origin, basis, axis = wrist(actor, side)
    center = np.asarray(fit["cuffCenter"])
    local = ((body["POSITION"] - origin) @ basis * 100 - center) @ axis
    near = (np.linalg.norm(local[:, [0, 2]], axis=1) < 12.0) & (
        np.abs(local[:, 1]) < 23
    )
    gap = local[:, 1] - fit["cuffLevel"]
    cuff = contour(local, faces, np.where(near, gap, abs(gap) + 1))
    ids, points, triangles = hand_patch(donor, side)
    axes = np.array(fit["handAxes"])
    mapped = (points @ axes.T + fit["handOffset"] - center) @ axis
    hand = contour(mapped, triangles, fit["handLevel"] - mapped[:, 1])
    if [len(cuff.points), len(hand.points)] != fit["ring"]:
        raise ValueError("Calibration does not match the two wrist contours")
    upper, lower, target, surface = join(cuff, hand, fit["phase"])
    ring = surface.slots[lower.stations()]
    shaped, distances = surface.fit(ring, target)
    if np.any(shaped[distances > 0, 1] >= fit["cuffLevel"]):
        raise ValueError("Fitted hand crosses the cuff")

    def world(v):
        return (v @ axis.T + center) @ basis.T * 0.01 + origin

    arm = actor.ids.index(actor.names[side + "ForeArm"])
    top = cuff_patch(body, upper, world(target), arm, chains[0])
    stations = upper.stations()
    seam = top["WEIGHTS_0"][stations, 1]
    pose = finger_weights(donor, side, ids, points, triangles)
    skin = wrist_weights(
        surface, ring, distances, seam, lower.interpolate(pose)[surface.first]
    )
    skin = reduce_skin(shaped @ axis.T + center, skin, side)
    joints, values = pack(skin, [*chains, arm])
    # Copy the seam identically, including the order of skin influences.
    joints[ring] = top["JOINTS_0"][stations]
    values[ring] = top["WEIGHTS_0"][stations]
    positions = world(shaped)
    normals = surface_normals(positions * 100, surface.faces)
    normals[ring] = top["NORMAL"][stations]
    slots = surface.slots
    attr = donor.a.meshes[0].primitives[0].attributes
    tangents = lower.interpolate(donor.get(attr.TANGENT)[ids])
    tangents[:, :3] = tangents[:, :3] @ (basis @ axes @ basis.T).T
    bottom = {
        "POSITION": positions[slots],
        "NORMAL": normals[slots],
        "TANGENT": tangent_frame(normals[slots], tangents),
        "JOINTS_0": joints[slots],
        "WEIGHTS_0": values[slots],
        "TEXCOORD_0": lower.interpolate(donor.uv[ids]),
    }
    return top, upper.faces, bottom, lower.faces, upper.retained


def build_rig(actor, doc, inverse, side):
    """Parent three finger chains to the existing palm pivot."""
    fit = FIT[side]
    origin, basis, _ = wrist(actor, side)
    parent = actor.names[side + "Curl1"]
    palm = actor.ids.index(parent)
    world = actor.transforms()
    root = world[parent]
    pole = (world[actor.names[side + "Grasp"], :3, 3] - origin) @ basis * 100
    pivot = (root[:3, 3] - origin) @ basis * 100
    close = Rotation.from_rotvec([0.0, 0.0, fit["shut"]])
    if not np.allclose(pivot + close.apply(fit["pole"] - pivot), pole, atol=0.0001):
        raise ValueError(f"{side} grasp marker moved relative to the cuff")
    skin = doc["skins"][0]["joints"]
    nodes = doc["nodes"]
    chain = [palm]
    centers = [root[:3, 3]]
    for suffix, k, point in zip(CHAINS, PARENTS, fit["pivots"], strict=True):
        center = origin + basis @ point * 0.01
        local = np.linalg.solve(root[:3, :3], center - centers[k])
        parent = skin[chain[k]]
        nodes[parent].setdefault("children", []).append(len(nodes))
        skin.append(len(nodes))
        nodes.append({"name": side + "Curl" + suffix, "translation": local.tolist()})
        bind = root.copy()
        bind[:3, 3] = center
        chain.append(len(inverse))
        centers.append(center)
        inverse.append(np.linalg.solve(bind, root @ actor.inv[palm]))
    return chain


def replace(actor, doc, binary, index, array, *, duplicate=False):
    """Write a dense mesh array using the existing attribute format.

    A new mesh part may retain a subset of a shared attribute. Give that
    part its own accessor so splitting a prop cannot change other parts.
    """
    original = actor.get(index)
    array = np.asarray(array)
    if (
        array.ndim != 2
        or array.shape[1] != original.shape[1]
        or not np.isfinite(array).all()
    ):
        raise ValueError("Invalid mesh array")
    if original.dtype.kind == "u" and (
        np.any(array < 0)
        or np.any(array > np.iinfo(original.dtype).max)
        or np.any(array != np.floor(array))
    ):
        raise ValueError("Joint index or vertex index out of range")
    array = np.ascontiguousarray(array, dtype=original.dtype)
    accessor = doc["accessors"][index]
    if duplicate:
        accessor = accessor.copy()
        index = len(doc["accessors"])
        doc["accessors"].append(accessor)
    out = doc["bufferViews"][accessor["bufferView"]].copy()
    out.update(byteOffset=len(binary), byteLength=array.nbytes)
    accessor.update(bufferView=len(doc["bufferViews"]), count=len(array), byteOffset=0)
    for k, f in (("min", np.min), ("max", np.max)):
        if k in accessor:
            accessor[k] = f(array, axis=0).tolist()
    doc["bufferViews"].append(out)
    binary.extend(array.tobytes())
    binary.extend(bytes(-len(binary) % 4))
    return index


def rebuild(actor, donor, doc, binary):
    check_mesh(actor, FOREST)
    check_mesh(donor, TOWN)
    mesh = doc["meshes"][0]["primitives"][0]
    attributes = mesh["attributes"]
    body = {key: actor.get(index) for key, index in attributes.items()}
    # Keep vertex IDs on the entire retained body. The quiver studs, for
    # example, use two specific vertices on the leather shoulder strap.
    original = np.arange(len(actor.v))
    faces = actor.faces
    inverse = list(actor.inv)
    patches, charts = [], []
    for side in FIT:
        chains = build_rig(actor, doc, inverse, side)
        body, faces, hand, tri, kept = attach(actor, donor, side, body, faces, chains)
        original = original[kept[kept < len(original)]]
        patches.append((hand, tri))
        charts.extend(wrist_atlas.charts(hand["TEXCOORD_0"], tri, actor.pic.size))
    mask = wrist_atlas.occupancy(body["TEXCOORD_0"], faces, actor.pic.size)
    boxes = wrist_atlas.layout(mask, charts)
    for patch, tri in patches:
        faces = np.vstack([faces, tri + len(body["POSITION"])])
        for key in attributes:
            body[key] = np.vstack([body[key], patch[key]])
    count = len(body["POSITION"])
    unused = np.setdiff1d(np.arange(count), original)
    if len(original) + len(unused) != count:
        raise ValueError("New mesh cannot retain all attachment vertex IDs")
    remap = np.r_[original, unused]
    order = np.argsort(remap)
    faces = remap[faces]
    for key, index in attributes.items():
        replace(actor, doc, binary, index, body[key][order])
    replace(actor, doc, binary, mesh["indices"], faces.reshape(-1, 1))
    replace(
        actor,
        doc,
        binary,
        doc["skins"][0]["inverseBindMatrices"],
        np.asarray(inverse).transpose(0, 2, 1).reshape(-1, 16),
    )
    wrist_atlas.transfer(actor, donor, doc, binary, boxes)


def bend_axes(actor, side):
    """Map calibrated bends into joint axes, including left-hand reflection."""
    frame = palm_frame(side) @ np.asarray(FIT[side]["handAxes"])
    root = actor.transforms()[actor.names[side + "Curl1"], :3, :3]
    local = np.linalg.solve(root, frame)
    local /= np.linalg.norm(local, axis=0)
    if not np.allclose(local.T @ local, np.eye(3), atol=1.0e-6):
        raise ValueError("Finger parent has nonuniform scale")
    return np.sign(np.linalg.det(local)) * local


def animate(actor, doc, binary, gestures):
    nodes = {n["name"]: k for k, n in enumerate(doc["nodes"])}
    bases = {side: bend_axes(actor, side) for side in FIT}
    for clip in doc["animations"]:
        times = actor.get(clip["samplers"][0]["input"]).ravel()
        for side in FIT:
            bends = gestures(actor, clip, side, times)
            if bends.shape != (len(times), len(CHAINS), 3):
                raise ValueError(f"Wrong finger count for {clip['name']}")
            local = bends @ bases[side].T
            for suffix, angles in zip(CHAINS, local.transpose(1, 0, 2), strict=True):
                key = (nodes[side + "Curl" + suffix], "rotation")
                q = Rotation.from_rotvec(angles).as_quat()
                q = validate(q, "rotation", len(q) - 1, clip["extras"]["loop"])
                append_track(doc, binary, clip, key, q)


def build(src, town, dst):
    import forest_purse
    from forest_gestures import Gestures
    from halberd import prop_scale

    for path in (src, town):
        if dst.resolve() == path.resolve() or (dst.exists() and dst.samefile(path)):
            raise ValueError("Use a separate output for the articulated actor")
    actor, doc = subset(src, ())
    donor, _ = subset(town, ())
    binary = bytearray(actor.data)
    rebuild(actor, donor, doc, binary)
    forest_purse.attach(
        actor, doc, binary, FIT["Right"], prop_scale(actor, "RobinHood")
    )
    animate(actor, doc, binary, Gestures(FIT))
    dst.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        staged = Path(tmp) / "articulated.glb"
        save(staged, doc, binary)
        packed = Path(tmp) / "packed.glb"
        export(staged, packed)
        packed.replace(dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("src", "town", "dst"):
        parser.add_argument(name, type=Path)
    build(**vars(parser.parse_args()))
