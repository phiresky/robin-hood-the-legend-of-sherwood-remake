"""Reconstruct the moving nock, string halves and crossbow bolt at sprite keys."""

from shutil import copyfile

import numpy as np
from scipy.spatial.transform import Rotation

from arsenal import ash, blade, box, cord, ivory, stick, trimesh
from carryfit import subset
from repair_cast import append_track, save, validate

BANKS = {
    "RobinHood",
    "RobinTown",
    "LadyMarian",
    "MerryManBow",
    "MerryManA",
    *(f"Archer{i:02}" for i in range(6)),
    *(f"Crossbowman{i:02}" for i in range(6)),
}
_LEFT = "Left crossbow string"
_RIGHT = "Right crossbow string"
_BOLT = "Crossbow bolt"
_DRAW = (
    "TransitionLoadingBow",
    "TransitionUnloadBow",
    "TransitionRaisingBow",
    "TransitionLoweringBow",
    "AimingWithBow",
    "ShootingWithBow",
)


def affected(bank, actions):
    """The stock changes in every visible crossbow pose, including melee."""
    if bank not in BANKS:
        return set()
    if bank.startswith("Crossbowman"):
        return set(actions)
    return {a for a in actions if a.startswith(_DRAW)}


def _attribute(doc, binary, values, indices=False):
    a = np.asarray(values, dtype="<u2" if indices else "<f4")
    view = len(doc["bufferViews"])
    doc["bufferViews"].append(
        {
            "buffer": 0,
            "byteOffset": len(binary),
            "byteLength": a.nbytes,
            "target": 34963 if indices else 34962,
        }
    )
    binary.extend(a.tobytes())
    binary.extend(bytes(-len(binary) % 4))
    doc["accessors"].append(
        {
            "bufferView": view,
            "componentType": 5123 if indices else 5126,
            "type": "SCALAR" if indices else "VEC3",
            "count": len(a),
            "min": np.atleast_1d(a.min(axis=0)).tolist(),
            "max": np.atleast_1d(a.max(axis=0)).tolist(),
        }
    )
    return len(doc["accessors"]) - 1


def _prop(doc, binary, names, parts, material):
    mesh = trimesh.util.concatenate([o for o, _ in parts])
    colors = np.vstack([np.tile(c, (len(o.vertices), 1)) for o, c in parts])
    primitive = {
        "attributes": {
            "POSITION": _attribute(doc, binary, mesh.vertices),
            "NORMAL": _attribute(doc, binary, mesh.vertex_normals),
            "COLOR_0": _attribute(doc, binary, colors),
        },
        "indices": _attribute(doc, binary, mesh.faces.ravel(), True),
        "material": material,
    }
    index = len(doc["meshes"])
    doc["meshes"].append({"name": names[0], "primitives": [primitive]})
    for name in names:
        doc["scenes"][doc.get("scene", 0)]["nodes"].append(len(doc["nodes"]))
        doc["nodes"].append({"name": name, "mesh": index, "scale": [0, 0, 0]})


def _stock(actor, doc, binary):
    # The static cord and the limbs are disconnected triangle groups. Only
    # remove the cord faces so this works with an already fitted stock mesh.
    mesh = actor.nodes[actor.names["Crossbow"]].mesh
    (pr,) = doc["meshes"][mesh]["primitives"]
    rgb = actor.get(pr["attributes"]["COLOR_0"])
    fixed = np.isclose(rgb, cord).all(axis=1)
    faces = actor.get(pr["indices"]).reshape(-1, 3)
    hide = fixed[faces].all(axis=1)
    if not hide.any() or not np.array_equal(hide, fixed[faces].any(axis=1)):
        raise ValueError("Expected separate static crossbow strings")
    pr["indices"] = _attribute(doc, binary, faces[~hide].ravel(), True)
    _prop(doc, binary, (_LEFT, _RIGHT), [stick(0, 1, 0.0055, cord)], pr["material"])
    _prop(
        doc,
        binary,
        (_BOLT,),
        [
            stick(0, 0.715, 0.010, ash),
            blade(0.706, 0.068, 0.025),
            box(0.041, 0.094, 0.005, ivory, 0.082),
            box(0.005, 0.094, 0.038, ivory, 0.082),
        ],
        pr["material"],
    )


def _axes(direction, normal):
    # Preserve roll about the shaft as the projectile turns out of the quiver.
    y = direction / np.linalg.norm(direction)
    x = np.cross(y, normal)
    if np.linalg.norm(x) < 1.0e-6:
        x = np.cross(y, np.eye(3)[np.argmin(abs(y))])
    x /= np.linalg.norm(x)
    return Rotation.from_matrix(np.column_stack((x, y, np.cross(x, y)))).as_quat()


def _put(t, node, k, p, q, s):
    t[node, "translation"][k] = p
    t[node, "rotation"][k] = q
    t[node, "scale"][k] = s


def _initialize(t, name, n):
    t[name, "translation"] = np.zeros((n + 1, 3))
    t[name, "rotation"] = np.tile([0.0, 0.0, 0.0, 1.0], (n + 1, 1))
    t[name, "scale"] = np.zeros((n + 1, 3))


def _hide(t, name, n):
    # Keep hidden keys at the nearest visible pose, to prevent interpolating
    # through the origin when a prop appears or disappears.
    mask = t[name, "scale"][:n].any(axis=1)
    visible = np.flatnonzero(mask)
    if len(visible):
        for k in np.flatnonzero(~mask):
            j = visible[np.abs(visible - k).argmin()]
            for path in ("rotation", "translation"):
                t[name, path][k] = t[name, path][j]


def _crossbow(name, t, n):
    for node in (_LEFT, _RIGHT, _BOLT):
        _initialize(t, node, n)
    for k in range(n):
        scale = t["Crossbow", "scale"][k]
        if not scale.any():
            continue
        p = t["Crossbow", "translation"][k]
        frame = Rotation.from_quat(t["Crossbow", "rotation"][k]).as_matrix()
        # The bow is braced muzzle-down, cocked, then lifted to lay a bolt
        # on the rail. Unloading uses a shorter reverse selection of keys.
        draw = 0.0
        bolt = False
        lift = 0.0
        if name.startswith(("TransitionLoadingBow", "TransitionUnloadBow")):
            j = (
                k
                if name.startswith("TransitionLoadingBow")
                else (15, 14, 13, 12, 11, 10, 2, 1, 0)[k]
            )
            draw = np.interp(j, [4, 5, 6, 7, 8, 9], [0, 0.05, 0.22, 0.52, 0.86, 1])
            bolt = j >= 11
            lift = max(0, 13 - j) * 0.08
        elif name.startswith("ShootingWithBow"):
            draw = float(k < 2)
            bolt = k < 2
        elif name.startswith(
            ("AimingWithBow", "TransitionRaisingBow", "TransitionLoweringBow")
        ):
            draw = 1.0
            bolt = True
        # Limb tips are at ±.272 of bind height. Slide the nock along
        # the rail to the trigger, then return it to the brace line.
        nock = np.array([0, 0.048, 0.285 - 0.449 * draw])
        for node, sign in ((_LEFT, 1), (_RIGHT, -1)):
            tip = np.array([sign * 0.47872, 0, 0.28512])
            delta = frame @ ((nock - tip) * scale)
            _put(
                t,
                node,
                k,
                p + frame @ (tip * scale),
                _axes(delta, frame[:, 1]),
                [scale[0], np.linalg.norm(delta), scale[0]],
            )
        if bolt:
            # Seat the nock first, then pivot the point down onto the rail.
            origin = p + frame @ (nock * scale)
            axis = frame @ np.array([0, lift, 1])
            _put(t, _BOLT, k, origin, _axes(axis, frame[:, 1]), scale)
    for node in (_LEFT, _RIGHT, _BOLT):
        _hide(t, node, n)
    return {_LEFT, _RIGHT, _BOLT}


def _bow(actor, bank, name, t, n, *, released=False):
    hero = bank in ("RobinHood", "LadyMarian")
    upper, lower = (
        ("Top string", "Bottom string") if hero else ("Upper string", "Lower string")
    )
    arrow = "ExtractionArrow" if hero else "Arrow"
    pr = actor.a.meshes[actor.nodes[actor.names[upper]].mesh].primitives[0]
    h = actor.get(pr.attributes.POSITION)[:, 1].max()
    half, depth = (0.34 * h, 0.13 * h) if hero else (0.356 * h, 0.129 * h)
    # Retain this character's own release timing, including the longer
    # frozen first pose used while turning to aim.
    if (arrow, "scale") not in t:
        _initialize(t, arrow, n)
        t[arrow, "scale"][:] = 1
    show = t[arrow, "scale"][:n].any(axis=1)
    length = 0.72 if bank == "LadyMarian" else 0.815
    for k in range(n):
        scale = t["Bow", "scale"][k]
        if not scale.any():
            continue
        grip = t["Bow", "translation"][k]
        frame = Rotation.from_quat(t["Bow", "rotation"][k]).as_matrix()
        up, front = frame[:, 1], frame[:, 2]
        load = name.startswith("TransitionLoadingBow")
        unload = name.startswith("TransitionUnloadBow")
        j = (6, 3, 2, 1, 0)[k] if unload else k
        hand = actor.transforms({a: v[k] for a, v in t.items()})
        wrist = hand[actor.names["RightHand"], :3, 3]
        fore = hand[actor.names["RightForeArm"], :3, 3]
        palm = wrist + 0.05 * (wrist - fore) / np.linalg.norm(wrist - fore)
        held = bool(show[k] and (not (load or unload) or j >= 4))
        nock = grip - depth * scale[2] * front
        if held:
            nock = palm
        elif name.startswith("ShootingWithBow") and k == 1 and not released:
            # Release in progress on the two Robin rigs.
            old = Rotation.from_quat(t[upper, "rotation"][k]).as_matrix()
            nock = t[upper, "translation"][k] + old[:, 1] * h * t[upper, "scale"][k, 1]
        for sign, node in ((1, upper), (-1, lower)):
            tip = grip + sign * half * scale[1] * up - depth * scale[2] * front
            delta = nock - tip
            _put(
                t,
                node,
                k,
                tip,
                _axes(delta, frame[:, 0]),
                [1.75, np.linalg.norm(delta) / h, 1.75],
            )
        if held or (load or unload) and j in (2, 3):
            start = nock if held else palm
            axis = grip - start
            if (load or unload) and j == 2:
                axis = np.array([-0.10, -0.92, 0.38])
            axis /= np.linalg.norm(axis)
            origin = start + length * axis if hero else start
            unit = 0.54 if hero else h * 1.034
            _put(t, arrow, k, origin, _axes(axis, up), [1, length / unit, 1])
    _hide(t, arrow, n)
    return {upper, lower, arrow}


def _loose(t, node, n):
    # Between the last held key and the hidden one the projectile travels
    # clear of the grip. Subsequent flight belongs to the game.
    held = np.flatnonzero(t[node, "scale"][:n].any(axis=1))
    if len(held):
        k = held[-1]
        forward = Rotation.from_quat(t[node, "rotation"][k]).as_matrix()[:, 1]
        t[node, "translation"][k + 1 : n] = t[node, "translation"][k] + 0.95 * forward


def prepare(bank, src, dest):
    """Write a fresh GLB without changing the source clip order or time keys."""
    if src.resolve() == dest.resolve():
        raise ValueError("Use a separate destination")
    if bank not in BANKS:
        dest.parent.mkdir(parents=True, exist_ok=True)
        copyfile(src, dest)
        return
    actor, doc = subset(src, ())
    binary = bytearray(actor.data)
    cross = bank.startswith("Crossbowman")
    if cross:
        if _BOLT in actor.names:
            raise ValueError("Crossbow bolt is already animated")
        _stock(actor, doc, binary)
    indices = {node["name"]: i for i, node in enumerate(doc["nodes"])}
    for clip in doc["animations"]:
        name = clip["name"]
        if not cross and not name.startswith(_DRAW):
            continue
        t = {
            (actor.nodes[c["target"]["node"]].name, c["target"]["path"]): actor.get(
                clip["samplers"][c["sampler"]]["output"]
            ).copy()
            for c in clip["channels"]
        }
        if ("Crossbow" if cross else "Bow", "scale") not in t:
            continue
        n = len(clip["extras"]["frames"])
        changed = _crossbow(name, t, n) if cross else _bow(actor, bank, name, t, n)
        for node in sorted(changed):
            if not t[node, "scale"].any():
                continue
            shaft = node in (_BOLT, "Arrow", "ExtractionArrow")
            if shaft and name.startswith("ShootingWithBow"):
                _loose(t, node, n)
            for key in ("translation", "rotation", "scale"):
                values = validate(t[node, key], key, n, clip["extras"]["loop"])
                append_track(doc, binary, clip, (indices[node], key), values)
                if shaft and key == "scale":
                    # Preserve shaft length during release in GLB viewers.
                    target = {"node": indices[node], "path": key}
                    sampler = next(
                        c["sampler"] for c in clip["channels"] if c["target"] == target
                    )
                    clip["samplers"][sampler]["interpolation"] = "STEP"
    save(dest, doc, binary)
