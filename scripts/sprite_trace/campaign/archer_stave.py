"""An articulated longbow for the Archer.

The grip follows the existing Bow transform. The wooden limbs bend at six
stations on either side while keeping their arc lengths and the two lengths
of cord fixed. The same geometry also serves clips with the bow at rest.
"""

import numpy as np
from scipy.spatial.transform import Rotation

from archer_forward import BOW
from archer_restore_wood import DEPTH, TIP
from forest_fingers import replace

# Metres in the frame of the grip. The nocking point is slightly above
# centre. Positive local Y points down when the Archer is drawing.
HALF = TIP * BOW[1]
REST = DEPTH * BOW[2]
OFFSET = HALF * (1.505 / 21.732732)
STATIONS = HALF * np.array([3.26, 6.0, 9.2, 12.5, 15.8, 18.9, 21.732732]) / 21.732732
ENDS = ((1, "Upper string"), (-1, "Lower string"))
WOOD = "Bow stave"
ROOT = "Archer rig"


def sections():
    y = STATIONS / BOW[1]
    blend = np.clip((y - 0.09) / 0.09, 0, 1)
    z = -REST * (y / TIP) ** 2 * blend**2 * (3 - 2 * blend)
    return np.column_stack((STATIONS, z))


def bend(length):
    """Solve the bend for a pull measured from the centre of the grip.

    Each segment turns progressively more from the handle to the horn.
    The two cord lengths fix the nock's height at any separation of
    the tips. Solve for the turn where their distance constraints agree.
    """
    distance = np.asarray(length, dtype=float)
    if (
        distance.ndim != 1
        or not np.isfinite(distance).all()
        or np.any(distance < REST - 1e-8)
        or np.any(distance > 0.88)
    ):
        raise ValueError("Invalid Archer draw length")
    points = sections()
    dy, dz = np.diff(points, axis=0).T
    mid = 0.5 * (STATIONS[:-1] + STATIONS[1:])
    profile = ((mid - STATIONS[0]) / (HALF - STATIONS[0])) ** 0.83
    angle = np.maximum(0.0, (distance - REST) / 0.81)
    for _ in range(7):
        a = angle[:, None] * profile
        c, s = np.cos(a), np.sin(a)
        y, z = dy * c + dz * s, dz * c - dy * s
        h = points[0, 0] + y.sum(1)
        depth = points[0, 1] + z.sum(1)
        level = -OFFSET * HALF / h
        error = h**2 + (depth + distance) ** 2 + level**2 - (HALF**2 + OFFSET**2)
        if np.all(np.abs(error) < 1e-13):
            break
        slope = (h - level**2 / h) * (z @ profile) - (depth + distance) * (y @ profile)
        angle = np.maximum(0.0, angle - error / (2 * slope))
    else:
        raise ValueError("Could not close the bowstring")
    path = points[0] + np.stack((y, z), axis=-1).cumsum(axis=1)
    path[distance <= REST] = points[1:]
    return path, np.column_stack((np.zeros(len(h)), level, -distance))


def joint(sign, number):
    return f"Bow {'upper' if sign == 1 else 'lower'} {number}"


def binding(vertices, first):
    """Give each ring one pair of weights to keep its cross section intact."""
    if vertices.shape != (1602, 3):
        raise ValueError("Expected the Archer's sixteen-sided longbow")
    # The belly is rounder than the back. The two edges on the X axis
    # locate the neutral plane even on an asymmetric ring.
    rings = vertices[:-2].reshape(-1, 16, 3)[:, [0, 8]].astype(float).mean(1)
    if not np.all(np.diff(rings[:, 1]) > 0):
        raise ValueError("Expected successive rings along the bow")
    y = np.r_[np.repeat(rings[:, 1], 16), rings[[0, -1], 1]] * BOW[1]
    indices = np.arange(len(STATIONS))
    t = np.interp(abs(y), STATIONS, indices)
    t = np.where(abs(t - np.rint(t)) < 2e-5, np.rint(t), t)
    low = np.floor(t).astype(int)
    high = np.ceil(t).astype(int)
    joints = np.zeros((len(y), 4), dtype=int)
    weights = np.zeros_like(joints, dtype=float)
    for col, idx, amount in ((0, low, 1 - (t - low)), (1, high, t - low)):
        offset = (y < 0) * (len(STATIONS) - 1)
        slot = first + idx + np.where(idx == 0, 0, offset)
        joints[:, col] = np.where(amount > 0, slot, 0)
        weights[:, col] = amount
    return joints, weights


def attach(actor, doc, binary):
    """Skin the stave without changing joint indices on the body or clip targets."""
    nodes = doc["nodes"]
    bow = actor.names["Bow"]
    rig = actor.names["Armature"]
    (scene,) = doc["scenes"]
    (skin,) = doc["skins"]
    if (
        WOOD in actor.names
        or ROOT in actor.names
        or nodes[bow].get("children")
        or "mesh" not in nodes[bow]
        or not {bow, rig}.issubset(scene["nodes"])
        or "skeleton" in skin
        or bow in skin["joints"]
    ):
        raise ValueError("Expected a rigid Archer bow beside the armature")
    mesh = nodes[bow]["mesh"]
    (p,) = doc["meshes"][mesh]["primitives"]
    attrs = p["attributes"]
    if set(attrs) != {"POSITION", "NORMAL", "COLOR_0"}:
        raise ValueError("Unexpected Archer stave attributes")
    body = doc["meshes"][0]["primitives"][0]["attributes"]
    joints, weights = binding(actor.get(attrs["POSITION"]), len(skin["joints"]))
    for key, values in (("JOINTS_0", joints), ("WEIGHTS_0", weights)):
        attrs[key] = replace(actor, doc, binary, body[key], values, duplicate=True)

    # Keep both the armature and the animated grip in the same skin hierarchy.
    # A separate scene-level mesh gets its complete transform from the joints.
    base = len(nodes)
    nodes.append({"name": ROOT, "children": [rig, bow]})
    nodes.append(
        {
            "name": WOOD,
            "skin": 0,
            "mesh": nodes[bow].pop("mesh"),
            "extras": {"propJoint": "Bow"},
        }
    )
    scene["nodes"] = [
        base if n == rig else base + 1 if n == bow else n for n in scene["nodes"]
    ]
    limbs = []
    for sign, _ in ENDS:
        for i in range(1, len(STATIONS)):
            limbs.append(len(nodes))
            nodes.append({"name": joint(sign, i)})
    nodes[bow]["children"] = limbs
    skin["joints"].extend([bow, *limbs])
    inverse = skin["inverseBindMatrices"]
    identity = np.tile(np.eye(4).reshape(1, 16), (len(limbs) + 1, 1))
    replace(actor, doc, binary, inverse, np.vstack((actor.get(inverse), identity)))


def joints(tracks, path):
    """Rotate each ring about its own centre in the unscaled mesh."""
    original = sections() / BOW[1:]
    target = path / BOW[1:]
    points = np.broadcast_to(original[:1], (len(target), 1, 2))
    directions = np.gradient(np.concatenate((points, target), axis=1), axis=1)[:, 1:]
    rest = np.gradient(original, axis=0)[1:]
    angle = np.arctan2(directions[:, :, 1], directions[:, :, 0]) - np.arctan2(
        rest[:, 1], rest[:, 0]
    )
    zeros = np.zeros(len(target))
    for sign, _ in ENDS:
        for i in range(1, len(STATIONS)):
            name = joint(sign, i)
            turn = Rotation.from_rotvec(
                np.column_stack((sign * angle[:, i - 1], zeros, zeros))
            )
            center = np.column_stack(
                (zeros, sign * target[:, i - 1, 0], target[:, i - 1, 1])
            )
            offset = turn.apply([0.0, sign * original[i, 0], original[i, 1]])
            tracks[name, "rotation"] = turn.as_quat()
            tracks[name, "translation"] = center - offset


def contact_error(tracks, px):
    """Measure gaps that can open when joints turn between GLB samples."""
    wood = Rotation.from_quat(tracks["Bow", "rotation"])
    points = []
    gaps = []
    for sign, part in ENDS:
        end = joint(sign, len(STATIONS) - 1)
        local = Rotation.from_quat(tracks[end, "rotation"]).apply(
            [0, sign * TIP, -DEPTH]
        )
        pin = wood.apply((local + tracks[end, "translation"]) * BOW)
        start = tracks[part, "translation"]
        gaps.append(start - (tracks["Bow", "translation"] + pin))
        cord = Rotation.from_quat(tracks[part, "rotation"])
        points.append(start + cord.apply(tracks[part, "scale"] * [0, 1.78, 0]))
    gaps.append(points[0] - points[1])
    return np.max(np.linalg.norm(gaps, axis=2), axis=0) * px


def draw(tracks, lengths, *, seat=1.0):
    """Move the limbs and strings together. Return the common nock in metres."""
    path, local = bend(lengths)
    # In the carry and equip clips the two straight pieces of cord meet at
    # the midpoint. Move their seam to the arrow seat before putting the
    # cord under load. This leaves both sides inextensible during the pull.
    seat = np.broadcast_to(np.asarray(seat, dtype=float), (len(path),))
    if not np.all((seat >= 0) & (seat <= 1)) or np.any(
        (seat < 1) & (np.asarray(lengths) > REST + 1e-8)
    ):
        raise ValueError("Seat the arrow before pulling the bowstring")
    local[:, 1] *= seat
    joints(tracks, path)
    center = tracks["Bow", "translation"]
    axis = Rotation.from_quat(tracks["Bow", "rotation"]).as_matrix()
    if not np.allclose(tracks["Bow", "scale"], BOW, atol=1e-7, rtol=0):
        raise ValueError("Unexpected bow scale during draw")
    nock = center + np.einsum("ijk,ik->ij", axis, local)
    y, z = path[:, -1].T
    for sign, name in ENDS:
        start = center + sign * y[:, None] * axis[:, :, 1] + z[:, None] * axis[:, :, 2]
        cord = HALF + sign * OFFSET * seat
        direction = (nock - start) / cord[:, None]
        x = np.cross(direction, axis[:, :, 2])
        x /= np.linalg.norm(x, axis=1, keepdims=True)
        frame = np.stack((x, direction, np.cross(x, direction)), axis=2)
        tracks[name, "translation"] = start
        tracks[name, "rotation"] = Rotation.from_matrix(frame).as_quat()
        ones = np.ones(len(center))
        tracks[name, "scale"] = np.column_stack((ones, cord / 1.78, ones))
    return nock
