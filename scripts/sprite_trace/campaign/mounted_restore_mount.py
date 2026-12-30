"""Preserve saddlecloth and hoof contact through the mounted rearing keys."""

from io import BytesIO

import numpy as np
from PIL import Image
from scipy.sparse import coo_matrix

from guard_restore_ik import apply, exp, log, norm, transpose, turn, unit
from mounted_restore_pose import descendants, local_changes, rotate, segment_frame

# Measured in each horse's sagittal plane, ordered through the rise and drop.
# Each row gives the saddle height, pitch and forward position, followed by
# the (height, forward) centers of the left and right forehooves, in pixels.
FRONT = np.array(
    [
        [56, 23, -3, 40, 36, 35, 26],
        [60, 40, -7, 78, 42, 56, 33],
        [60, 43, -8, 74, 43, 68, 46],
        [60, 41, -7, 54, 43, 75, 46],
        [59, 34, -5, 42, 42, 59, 52],
        [56, 24, -3, 31, 40, 37, 48],
        [53, 13, -1, 15, 31, 22, 36],
    ],
    float,
)
SIDE = np.array(
    [
        [55, 19, -3, 24, 41, 25, 25],
        [58, 31, -6, 51, 36, 43, 25],
        [60, 41, -8, 80, 41, 56, 33],
        [60, 43, -8, 75, 45, 68, 46],
        [60, 39, -7, 52, 44, 72, 47],
        [58, 29, -5, 38, 42, 54, 54],
        [55, 17, -2, 21, 37, 29, 47],
    ],
    float,
)


def rear_targets(rows):
    curves = {
        "DyingUpright": (2, FRONT),
        "TransitionWaitingAlertedWaitingUpright": (3, FRONT),
        "DyingSword": (1, SIDE),
        "ExecutingSword": (2, SIDE),
    }
    selection = []
    for i, (name, k) in enumerate(rows):
        if name in ("WakingUp", "BeingTied"):
            selection.append((i, FRONT[3]))
        if name == "ExecutingSword" and k == 9:
            selection.append((i, SIDE[-1]))
        if name in curves:
            offset, curve = curves[name]
            if 0 <= k - offset < len(curve):
                selection.append((i, curve[k - offset]))
    return np.array([i for i, _ in selection]), np.array([r for _, r in selection])


def surface_rgb(a):
    """Sample original surface colors at vertices to distinguish hem from legs."""
    mesh = a.a.meshes[0].primitives[0]
    uv = a.get(mesh.attributes.TEXCOORD_0)
    tex = a.a.materials[mesh.material].pbrMetallicRoughness.baseColorTexture.index
    image = a.a.images[a.a.textures[tex].source]
    with Image.open(BytesIO(a.view(image.bufferView))) as im:
        rgb = np.asarray(im.convert("RGB"))
    h, w = rgb.shape[:2]
    x, y = (uv * [w, h]).astype(int).T
    return rgb[y.clip(0, h - 1), x.clip(0, w - 1)].astype(float)


def skin(a):
    """Let the gold pendants follow the cloth, not the swinging hind legs.

    Solve the transition over actual mesh edges, joining duplicate UV-seam
    vertices while keeping nearby but disconnected surfaces separate.
    """
    joints = a.j.copy()
    weights = a.w.copy()
    ids = {a.nodes[node].name: i for i, node in enumerate(a.ids)}
    x, y, _ = a.v.T
    r, g, b = surface_rgb(a).T
    # In all three livery colors the gold embroidery is brighter than the coat.
    trim = (r > 135) & (g > 68) & (r - b > 67) & (g > r * 0.402) & (y > 0.544)
    horse = joints[:, 0] < ids["Hips"]
    region = horse & (y > 0.425) & (y < 0.88)
    keep = np.flatnonzero(region)
    vertices, index = np.unique(a.v[keep].round(5), axis=0, return_inverse=True)
    count = len(vertices)
    lookup = np.full(len(x), -1, int)
    lookup[keep] = index
    f = lookup[a.faces[region[a.faces].all(1)]]
    e = np.vstack((f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]))
    d = norm(vertices[e[:, 0]] - vertices[e[:, 1]])[:, 0]
    adj = coo_matrix(
        (1.0 / np.maximum(0.006, d), (e[:, 0], e[:, 1])), shape=(count, count)
    ).tocsr()
    adj = adj + adj.T
    adj = adj.multiply(1.0 / np.asarray(adj.sum(1)).clip(min=1.0e-6)).tocsr()
    gold = np.zeros(count)
    np.maximum.at(gold, index, trim[keep].astype(float))
    # Carry the embroidery cue through the darker folds.
    for _ in range(7):
        gold = np.maximum(gold, (adj @ gold) * 0.94)
    temp = np.zeros((count, ids["Hips"]))
    np.add.at(temp, (index[:, None], joints[keep]), weights[keep])
    temp /= temp.sum(1, keepdims=True)
    level = vertices[:, 1]
    near_tail = (vertices[:, 2] < -0.59) & (level > 0.595)
    root = ids["Barrel"]
    for name in ("LeftFore", "RightFore", "LeftHind", "RightHind", "Tail"):
        target = ids[name]
        pair = temp[:, target] + temp[:, root]
        if name == "Tail":
            taper = np.clip((level - 0.595) / 0.1, 0.0, 1.0) * np.clip(
                (0.87 - level) / 0.1, 0.0, 1.0
            )
            window = near_tail
            paint = 0.0
            pin = 0.065
        else:
            top = 0.745 if "Hind" in name else 0.67
            taper = np.clip((level - 0.43) / 0.062, 0.0, 1.0) * np.clip(
                (top - level) / 0.065, 0.0, 1.0
            )
            side = 1 if "Left" in name else -1
            longitudinal = (
                (vertices[:, 2] < -0.15) if "Hind" in name else (vertices[:, 2] > 0.07)
            )
            window = longitudinal & (vertices[:, 0] * side > 0.011)
            paint = gold
            pin = 0.022
        part = temp[:, target].copy()
        initial = part.copy()
        mix = taper * window * (pair > 0.05)
        for _ in range(25):
            step = np.minimum(pair, adj @ part)
            smooth = (initial * pin + (1.0 - pin) * step) * (1.0 - paint)
            part = initial + mix * (smooth - initial)
        temp[:, target] = part
        temp[:, root] = pair - part
    top = np.argsort(-temp, axis=1)[:, :4]
    influence = np.take_along_axis(temp, top, axis=1)
    influence /= influence.sum(1, keepdims=True)
    joints[keep] = top[index]
    weights[keep] = influence[index]
    joints[weights == 0] = 0
    return joints, weights


def bind(a, name):
    return -a.inv[a.ids.index(a.names[name]), :3, 3].astype(float)


def bend(a, m, name, yaw, goal):
    """Two rigid segments in the sagittal plane. Planted feet stay fixed."""
    root, shin, ankle, hoof = [name + k for k in ("", "Cannon", "Pastern", "Hoof")]
    front = "Fore" in name
    start, b, c, d = [bind(a, n) for n in (root, shin, ankle, hoof)]
    n = a.names
    barrel = m[:, n["Barrel"]]
    # Anchor the moving forearm at the cloth opening, lower than the hidden
    # shoulder. This keeps the upper limb from emerging through the chest.
    pivot = start + (0.34 if front else 0.14) * (b - start)
    origin = barrel[:, :3, 3] + barrel[:, :3, :3] @ (pivot - bind(a, "Barrel"))
    if front:
        pitch = np.clip(0.54 - (goal[:, 1] - 0.34) * 1.12, -0.87, 0.55)
        hoof_axis = yaw @ exp(pitch[:, None] * [1.0, 0.0, 0.0])
        toe = apply(yaw, goal)
        foot = toe + hoof_axis @ (c - d)
    else:
        foot = m[:, n[ankle], :3, 3]
    vector = apply(transpose(yaw), foot - origin)
    dist = norm(vector)
    along = unit(vector)
    upper = float(norm(b - pivot)[0])
    lower = float(norm(c - b)[0])
    extra = np.maximum(dist - (upper + lower) * 0.993, 0.0)
    if front:
        # Keep the shoulder under the caparison at the furthest extension.
        trim = np.maximum(extra - 0.079, 0.0)
        slide = apply(yaw, along * trim)
        foot -= slide
        toe -= slide
        extra -= trim
        dist -= trim
    origin += apply(yaw, along * extra)
    dist -= extra
    tangent = unit(np.cross(along, [1.0, 0.0, 0.0]))
    if not front:
        tangent *= -1.0
    axis = np.clip((upper**2 - lower**2 + dist**2) / (2.0 * dist), -upper, upper)
    hinge = origin + apply(
        yaw, along * axis + tangent * np.sqrt(np.maximum(0.0, upper**2 - axis**2))
    )
    origin -= unit(hinge - origin) * norm(pivot - start)
    for joint, anchor, tip, neutral in (
        (root, origin, hinge, b - start),
        (shin, hinge, foot, c - b),
    ):
        direction = unit(apply(transpose(yaw), tip - anchor))
        original = np.broadcast_to(unit(neutral), direction.shape)
        m[:, n[joint], :3, 3] = anchor
        m[:, n[joint], :3, :3] = (
            yaw
            @ segment_frame(direction, [1.0, 0.0, 0.0])
            @ transpose(segment_frame(original, [1.0, 0.0, 0.0]))
        )
    if front:
        for joint, anchor in ((ankle, foot), (hoof, toe)):
            m[:, n[joint], :3, :3] = hoof_axis
            m[:, n[joint], :3, 3] = anchor
    return (root, shin, ankle, hoof)


def rear(a, w, rows, px):
    selection, curve = rear_targets(rows)
    if not len(selection):
        return w, {}
    n = a.names
    height, pitch, z = curve[:, :3].T
    m = w[selection].copy()
    old = m[:, n["Barrel"]].copy()
    heading = np.arctan2(old[:, 0, 2], old[:, 2, 2])
    yaw = exp(heading[:, None] * [0.0, 1.0, 0.0])
    # Keep the saddle on its lateral trajectory, including the turn to combat.
    local = apply(transpose(yaw), old[:, :3, 3])
    local[:, 1] = height / px
    local[:, 2] = z / px
    new = old.copy()
    new[:, :3, :3] = yaw @ exp(-np.radians(pitch)[:, None] * [1.0, 0.0, 0.0])
    new[:, :3, 3] = apply(yaw, local)
    delta = new @ np.linalg.inv(old)
    m[:, n["Barrel"]] = new
    for branch in ("Tail", "Neck"):
        group = descendants(a, n[branch])
        m[:, group] = delta[:, None] @ m[:, group]
    # The upper body balances against the rise. The hips stay seated.
    rider = descendants(a, n["Hips"])
    hips = m[:, n["Hips"], :3, 3].copy()
    shift = apply(delta[:, :3, :3], hips) + delta[:, :3, 3] - hips
    m[:, rider, :3, 3] += shift[None]
    raise_angle = np.radians(np.maximum(0.0, pitch - 10.0))
    rotate(
        a,
        m,
        "Tail",
        yaw @ exp(raise_angle[:, None] * [2.12, 0.0, 0.0]) @ transpose(yaw),
    )
    joints = ["Barrel", "Hips", "Tail"]
    for side, sign, j in (("Left", 1, 3), ("Right", -1, 5)):
        goal = (
            np.column_stack(
                [sign * 5.5 * np.ones(len(m)), curve[:, j] - 1.4, curve[:, j + 1]]
            )
            / px
        )
        joints.extend(bend(a, m, side + "Fore", yaw, goal))
        joints.extend(bend(a, m, side + "Hind", yaw, None))
    world = w.copy()
    world[selection] = m
    tracks = local_changes(a, world, joints)
    for name in ("Barrel", "LeftFore", "RightFore", "LeftHind", "RightHind"):
        parent = world[:, 0 if name == "Barrel" else n["Barrel"]]
        tracks[name, "translation"] = apply(
            transpose(parent[:, :3, :3]), world[:, n[name], :3, 3] - parent[:, :3, 3]
        )
    return world, tracks


def relax(rows, value):
    diff = np.diff(value, axis=0)
    active = np.array([k > 0 for _, k in rows[1:]], float)
    blend = 0.19 * active[:, None] * diff
    current = value.copy()
    current[:-1] += blend
    current[1:] -= blend
    return current


def bounded(v, limit):
    return v * np.minimum(1.0, limit / np.maximum(norm(v), 1.0e-8))


def neck(a, w, rows, px, markers, gain=1.0, reach=0.076):
    """Align the crest of the bridle and the muzzle to their measured rays.

    The base of the neck can slide a short distance under the breast cloth.
    The poll-to-muzzle length and both cheek discs remain rigid.
    """
    base = w[:, a.names["Barrel"]]
    joint = w[:, a.names["Neck"]]
    poll = w[:, a.names["Poll"]]
    start = joint[:, :3, 3]
    R = joint[:, :3, :3]
    S = poll[:, :3, :3]
    extent = poll[:, :3, 3] - start
    crest = np.array([-0.071, 0.031, 0.091])
    muzzle = np.array([-0.108, -0.229, 0.190])
    target, tip = markers.transpose(1, 0, 2) / px
    swing = turn(S @ unit(muzzle - crest), unit(tip - target))
    # Retain part of the sculpted turn and suppress one-pixel nods.
    correction = bounded(relax(rows, swing), 0.62) * gain * 0.82
    head = exp(correction) @ S
    aim = target - head @ crest - start
    delta = turn(unit(extent), unit(aim))
    axis = exp(bounded(relax(rows, delta), 0.67) * gain)
    yaw = exp(np.arctan2(base[:, 0, 2], base[:, 2, 2])[:, None] * [0.0, 1.0, 0.0])
    actual = apply(axis, extent)
    local = apply(transpose(yaw), actual)
    local[:, 2] = np.maximum(local[:, 2], -0.012)
    axis = exp(turn(unit(actual), unit(apply(yaw, local)))) @ axis
    new = axis @ R
    # Limit neck extension and local poll flexion under a raised head.
    flex = transpose(new) @ head
    head = new @ exp(bounded(log(flex), 0.61))
    desired = target - head @ crest - start
    slide = unit(desired) * np.clip(norm(desired) - norm(extent), -0.02, reach)
    anchor = start + relax(rows, slide) * gain
    world = w.copy()
    world[:, a.names["Neck"], :3, :3] = new
    world[:, a.names["Neck"], :3, 3] = anchor
    world[:, a.names["Poll"], :3, :3] = head
    world[:, a.names["Poll"], :3, 3] = anchor + apply(axis, extent)
    changes = local_changes(a, world, ("Neck", "Poll"))
    changes["Neck", "translation"] = apply(
        transpose(base[:, :3, :3]), anchor - base[:, :3, 3]
    )
    return world, changes
