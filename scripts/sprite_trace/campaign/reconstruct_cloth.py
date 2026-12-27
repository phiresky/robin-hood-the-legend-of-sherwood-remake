"""Bake damped hem movement into standard glTF skin joints and sprite keys."""

from pathlib import Path
from shutil import copyfile

import numpy as np
from batches import height
from carryfit import subset
from refine_soldiers import world
from repair_cast import append_track, save, tracks_for, validate
from scipy.spatial.transform import Rotation

# natural frequency in rad/s, damping ratio, maximum angular deflection
FABRICS = {
    "LadyMarian": (18, 0.72, 0.20),
    "MarianneWedding": (15, 0.80, 0.16),
    "Friar Tuck": (21, 0.83, 0.12),
    "Priest": (20, 0.78, 0.14),
    "WomanCivilianRich": (17, 0.77, 0.16),
    **{f"Officer0{i}": (16, 0.68, 0.22) for i in range(2, 6)},
}
BANKS = tuple(FABRICS)


def _bands(bank, v):
    """Separate the trailing fabric from the shoe and greave volumes."""
    x, y, z = v.T
    edge = np.abs(x)
    if bank.startswith("Officer"):
        back = np.maximum((-z - 0.055) / 0.115, (edge - 0.275) / 0.105)
        strength = np.minimum(back, (0.82 - y) / 0.32)
    else:
        hem = {
            "LadyMarian": 0.075,
            "MarianneWedding": 0.048,
            "WomanCivilianRich": 0.075,
            "Friar Tuck": 0.16,
            "Priest": 0.16,
        }[bank]
        strength = (0.74 - y) / 0.33
        if bank in ("LadyMarian", "MarianneWedding"):
            # Give the train more freedom than the folds over the boots.
            strength = np.minimum(
                strength, 0.56 + 0.52 * np.clip((0.09 - z) / 0.20, 0, 1)
            )
        strength = np.minimum(strength, (y - hem + 0.035) / 0.06)
    return np.rint(2 * np.clip(strength, 0, 1)).astype(int)


def _cloak(bank, actor, doc, bind, joints, binary):
    if not (bank.startswith("Officer") or bank == "LadyMarian"):
        return []
    x, y, z = actor.v.T
    edge = np.abs(x)
    if bank == "LadyMarian":
        extent = np.maximum((-z - 0.015) / 0.08, (edge - 0.12 - 0.11 * (1 - y)) / 0.09)
        extent = np.minimum(extent, (0.143 - z) / 0.125)
    else:
        extent = np.maximum((-z - 0.052) / 0.09, (edge - 0.262) / 0.105)
    extent = np.minimum(extent, (1.27 - y) / 0.33)
    # The skin is continuous where the fabric meets the legs. Diffuse
    # the attachment weight over welded edges, including UV boundaries.
    from scipy.sparse import coo_matrix

    _, idx = np.unique(actor.v, axis=0, return_inverse=True)
    idx = idx.ravel()
    f = idx[actor.faces].ravel()
    g = idx[actor.faces][:, [1, 2, 0]].ravel()
    graph = coo_matrix((np.ones(len(f)), (f, g)), shape=(idx.max() + 1,) * 2).tocsr()
    graph = graph + graph.T
    degree = np.maximum(graph.sum(axis=1).A1, 1)
    amount = np.bincount(idx, weights=np.clip(extent, 0, 1)) / np.bincount(idx)
    for _ in range(12):
        amount = 0.5 * amount + 0.5 * (graph @ amount) / degree
    amount = amount[idx]
    # The source mesh connects the train to both boots. Open only
    # triangles crossing that seam below the waist.
    face = actor.faces
    cloaked = amount > 0.5
    rip = (cloaked[face].sum(axis=1) % 3 != 0) & (y[face].max(axis=1) < 0.96)
    from scipy.sparse.csgraph import connected_components

    edge = idx[face[~rip]]
    open_graph = coo_matrix(
        (np.ones(edge.size), (edge.ravel(), np.roll(edge, 1, axis=1).ravel())),
        shape=graph.shape,
    )
    _, island = connected_components(open_graph, directed=False)
    area = np.bincount(island)
    cut = face[(~rip) & (area[island[idx[face[:, 0]]]] >= 20)].reshape(-1)
    acc = doc["accessors"][doc["meshes"][0]["primitives"][0]["indices"]]
    buf = doc["bufferViews"][acc["bufferView"]]
    start = buf.get("byteOffset", 0) + acc.get("byteOffset", 0)
    binary[start : start + cut.nbytes] = cut.tobytes()
    acc.update(count=len(cut))
    if "max" in acc:
        acc.update(max=[int(cut.max())], min=[int(cut.min())])
    skin = doc["skins"][0]
    nodes = []
    for side in ("Left", "Right"):
        for joint in ("UpLeg", "Leg", "Foot", "ToeBase"):
            parent = actor.names[side + joint]
            index = skin["joints"].index(parent)
            # Keep all four weight channels on the same side of the opening.
            mask = (actor.j == index) & (actor.w > 0) & cloaked[:, None]
            if not mask.any():
                continue
            node = len(doc["nodes"])
            doc["nodes"].append({"name": side + "Cape" + joint + "Panel"})
            doc["nodes"][parent].setdefault("children", []).append(node)
            joints[mask] = len(bind)
            skin["joints"].append(node)
            bind.append(bind[index])
            nodes.append((node, parent))
    return nodes


def _trail(bank, actor, clip, nodes):
    # Reorient only the cloak material on the stride. Drive it from
    # the upper back so a leading boot cannot pull the train forward.
    frames = clip.extras["frames"]
    tracks = tracks_for(actor, clip)
    pose = np.array([world(actor, tracks, k) for k in range(len(frames))])
    bind = actor.transforms()
    back = actor.names["Spine"]
    back_motion = pose[:, back] @ np.linalg.inv(bind[back])
    hip = actor.names["Hips"]
    pelvic = pose[:, hip] @ np.linalg.inv(bind[hip])
    forward = 0.65 * back_motion[:, :3, 2] + 0.35 * pelvic[:, :3, 2]
    yaw = 0.48 * np.arctan2(forward[:, 0], forward[:, 2])
    pin = np.array([0, 1.22 if bank == "LadyMarian" else 1.35, -0.10, 1])
    center = (back_motion @ pin)[:, :3]
    lag = _lag(center[:, None], frames, clip.extras["loop"], 13, 0.70)[:, 0]
    run = clip.name == "RunningUpright"
    pitch = (0.78 if run else 0.28) + np.clip(-1.3 * lag[:, 1], -0.16, 0.16)
    swing = np.clip(lag[:, 0] * 1.7, -0.20, 0.20)
    turn = Rotation.from_euler("YXZ", np.stack([yaw, pitch, swing], axis=1)).as_matrix()
    transform = back_motion.copy()
    transform[:, :3, :3] = turn
    transform[:, :3, 3] = center - turn @ pin[:3]
    for node, parent in nodes:
        local = np.linalg.solve(pose[:, parent], transform @ bind[parent])
        q = Rotation.from_matrix(local[:, :3, :3]).as_quat()
        yield node, "rotation", q
        yield node, "translation", local[:, :3, 3]


def _lining(actor, doc, binary, joints):
    """Provide an ivory underskirt where the train formerly closed the gown."""
    n = 48
    t, theta = np.meshgrid(
        np.linspace(0, 1, 18), np.arange(n) * 2 * np.pi / n, indexing="ij"
    )
    t, theta = t.ravel(), theta.ravel()
    fold = np.cos(theta * 12)
    radius = 0.134 + 0.093 * t + 0.011 * fold * t
    pos = np.stack(
        [
            radius * np.sin(theta),
            1.04 - 0.93 * t,
            0.004 + 0.74 * radius * np.cos(theta),
        ],
        axis=1,
    )
    normal = np.stack([np.sin(theta), np.zeros_like(t), np.cos(theta)], axis=1)
    tangent = np.stack(
        [np.cos(theta), np.zeros_like(t), -np.sin(theta), np.ones_like(t)], axis=1
    )
    # Use the pale folded linen from the front of the same garment.
    # Stay in one UV island so no panel samples the red cloak texture.
    candidates = np.flatnonzero(
        (actor.v[:, 2] > 0.14)
        & (np.abs(actor.v[:, 0]) < 0.17)
        & (actor.v[:, 1] < 0.9)
        & (actor.v[:, 1] > 0.20)
    )
    tex = np.asarray(actor.pic)
    size = np.array(actor.pic.size)
    centers = (actor.uv[candidates] * size).astype(int)
    offsets = np.mgrid[-9:10:2, -9:10:2].reshape(2, -1).T
    x, y = np.clip(centers[:, None] + offsets, 0, size - 1).transpose(2, 0, 1)
    error = np.linalg.norm(tex[y, x] - [171, 136, 104], axis=2)
    center = centers[np.argmin(error.max(1) + error.mean(1))]
    uv = (center + np.stack([8 * np.sin(theta * 4), 16 * t - 8], axis=1)) / size
    left = 0.5 + 0.48 * np.sin(theta)
    low = np.clip((t - 0.28) * 1.95, 0.01, 0.99)
    w = np.stack(
        [left * (1 - low), left * low, (1 - left) * (1 - low), (1 - left) * low], axis=1
    )
    names = [doc["nodes"][i]["name"] for i in doc["skins"][0]["joints"]]
    basis = [names.index(s + k) for s in ("Left", "Right") for k in ("UpLeg", "Hem1")]
    extra = {
        "POSITION": pos,
        "NORMAL": normal,
        "TANGENT": tangent,
        "TEXCOORD_0": uv,
        "JOINTS_0": np.tile(basis, (len(pos), 1)),
        "WEIGHTS_0": w,
    }
    mesh = doc["meshes"][0]["primitives"][0]

    def store(index, values):
        acc = doc["accessors"][index]
        view = doc["bufferViews"][acc["bufferView"]]
        data = np.asarray(values, dtype=actor.get(index).dtype)
        acc.update(count=len(data), byteOffset=0)
        if "max" in acc:
            acc.update(max=data.max(0).tolist(), min=data.min(0).tolist())
        view.update(byteOffset=len(binary), byteLength=data.nbytes)
        binary.extend(data.tobytes())
        binary.extend(bytes(-len(binary) % 4))

    for name, i in mesh["attributes"].items():
        old = joints if name == "JOINTS_0" else actor.get(i)
        store(i, np.concatenate([old, extra[name]]))
    i = mesh["indices"]
    acc = doc["accessors"][i]
    start = doc["bufferViews"][acc["bufferView"]]["byteOffset"]
    indices = np.frombuffer(
        binary, dtype=actor.get(i).dtype, count=acc["count"], offset=start
    ).copy()
    a = np.arange(len(pos) - n) + len(actor.v)
    b = a + np.where((a - len(actor.v)) % n == n - 1, 1 - n, 1)
    panels = np.stack([a, a + n, b, b, a + n, b + n], axis=1)
    store(i, np.r_[indices, panels.ravel()][:, None])


def _skin(bank, actor, doc, binary):
    skin = doc["skins"][0]
    attrs = doc["meshes"][0]["primitives"][0]["attributes"]
    orig = actor.get(attrs["JOINTS_0"])
    joints = orig.copy()
    band = _bands(bank, actor.v)
    inverse = actor.get(skin["inverseBindMatrices"])
    bind = list(inverse)
    additions = []
    for side in ("Left", "Right"):
        parent = actor.names[side + "Leg"]
        index = skin["joints"].index(parent)
        for tier in (1, 2):
            mask = (orig == index) & (band[:, None] == tier) & (actor.w > 0)
            if not mask.any():
                raise ValueError(f"{bank}: no fabric on {side} band {tier}")
            # Replace only the shin's contribution. Each new joint has
            # the same bind pose, keeping the original four weights,
            # static geometry and boot anchors exactly intact.
            node = len(doc["nodes"])
            doc["nodes"].append({"name": f"{side}Hem{tier}"})
            doc["nodes"][parent]["children"].append(node)
            joints[mask] = len(bind)
            skin["joints"].append(node)
            bind.append(inverse[index])
            additions.append((node, tier))
    cape = _cloak(bank, actor, doc, bind, joints, binary)
    acc = doc["accessors"][attrs["JOINTS_0"]]
    buf = doc["bufferViews"][acc["bufferView"]]
    start = buf.get("byteOffset", 0) + acc.get("byteOffset", 0)
    binary[start : start + joints.nbytes] = joints.tobytes()
    if "max" in acc:
        acc["max"] = joints.max(0).tolist()
    # The expanded inverse bind palette needs a separate contiguous block.
    acc = doc["accessors"][skin["inverseBindMatrices"]]
    data = np.asarray(bind, dtype="<f4")
    view = doc["bufferViews"][acc["bufferView"]]
    view.update(byteOffset=len(binary), byteLength=data.nbytes)
    acc.update(count=len(bind), byteOffset=0)
    binary.extend(data.tobytes())
    if bank == "LadyMarian":
        _lining(actor, doc, binary, joints)
    return additions, cape


def _lag(position, frames, loop, frequency, damping):
    # Solve a spring following both ankle anchors at 100 Hz. A linear
    # ramp between sprite keys honors the variable delay of each key.
    ticks = (np.asarray(frames)[:, 0] + 1) * 4
    next_pos = np.roll(position, -1, axis=0)
    velocity = (next_pos - position) / (ticks[:, None, None] * 0.01)
    if not loop:
        velocity[-1] = 0
    mass = position[0].copy()
    speed = np.zeros_like(mass)
    lag = np.empty_like(position)
    cycles = (
        1 + int(np.ceil(7 / (frequency * damping * 0.01 * ticks.sum()))) if loop else 1
    )
    for _ in range(cycles):
        for k, ramp in enumerate(velocity):
            anchor = position[k].copy()
            lag[k] = mass - anchor
            for _ in range(ticks[k]):
                speed += 0.01 * (
                    frequency**2 * (anchor - mass) - 2 * damping * frequency * speed
                )
                mass += 0.01 * speed
                anchor += 0.01 * ramp
    if not loop:
        lag[-1] = 0
    return lag


def _motion(bank, actor, clip):
    frames = clip.extras["frames"]
    tracks = tracks_for(actor, clip)
    ids = [actor.names[s + j] for s in ("Left", "Right") for j in ("Leg", "Foot")]
    pose = np.array([world(actor, tracks, k)[ids] for k in range(len(frames))])
    knee = pose[:, ::2, :3, 3]
    ankle = pose[:, 1::2, :3, 3]
    freq, damping, limit = FABRICS[bank]
    # The two folds share some of the impulse across the cloth.
    offset = _lag(ankle, frames, clip.extras["loop"], freq, damping)
    offset = 0.66 * offset + 0.34 * offset.mean(axis=1, keepdims=True)
    # Forward movement is applied by the game rather than the root joint.
    # Include its drag without accumulating translation at the loop seam.
    if clip.name.startswith(("Running", "Walking", "Strafing")):
        heading = (
            [1, 0, 0]
            if clip.name.startswith("StrafingRight")
            else [-1, 0, 0]
            if clip.name.startswith("StrafingLeft")
            else [0, 0, 1]
            if clip.name.startswith("WalkingBackwards")
            else [0, 0, -1]
        )
        speed = (
            sum(f[1] for f in frames)
            * 25
            / (height(bank) * sum(f[0] + 1 for f in frames))
        )
        offset += 0.044 * speed * np.array(heading)
    offset[:, :, 1] = 0
    # Rotate around the knee in the current local basis. Preserve limb
    # length, and bound the impulse from a roll or an abrupt pose cut.
    arm = ankle - knee
    spin = np.cross(arm, offset) / np.sum(arm**2, axis=2, keepdims=True)
    mag = np.linalg.norm(spin, axis=2, keepdims=True)
    spin *= limit * np.tanh(mag / limit) / np.maximum(mag, 1e-8)
    basis = pose[:, ::2, :3, :3]
    basis = basis / np.linalg.norm(basis, axis=2, keepdims=True)
    return np.einsum("ntij,nti->ntj", basis, spin)


def prepare(bank, src, dest):
    """Apply once to the finished animated model, then rebake all rows."""
    source, target = Path(src), Path(dest)
    if source.resolve() == target.resolve() or (
        target.exists() and source.samefile(target)
    ):
        raise ValueError("Use a separate output GLB")
    target.parent.mkdir(parents=True, exist_ok=True)
    if bank not in BANKS:
        return copyfile(source, target)
    actor, doc = subset(source, ("",))
    if "LeftHem1" in actor.names:
        raise ValueError("Hem motion has already been applied")
    binary = bytearray(actor.data)
    nodes, cape = _skin(bank, actor, doc, binary)
    for clip, raw in zip(actor.a.animations, doc["animations"], strict=True):
        n = len(clip.extras["frames"])
        if n < 2:
            continue
        spin = _motion(bank, actor, clip)
        for i, (node, tier) in enumerate(nodes):
            rotation = Rotation.from_rotvec(spin[:, i // 2] * (tier / 2)).as_quat()
            keys = validate(
                np.vstack([rotation, rotation[-1]]), "rotation", n, clip.extras["loop"]
            )
            append_track(doc, binary, raw, (node, "rotation"), keys)
        if cape and clip.name in (
            "RunningUpright",
            "WalkingUpright",
            "WalkingAlerted",
            "WalkingStairs",
        ):
            for node, path, values in _trail(bank, actor, clip, cape):
                keys = validate(
                    np.vstack([values, values[-1]]), path, n, clip.extras["loop"]
                )
                append_track(doc, binary, raw, (node, path), keys)
    save(target, doc, binary)
    return target
