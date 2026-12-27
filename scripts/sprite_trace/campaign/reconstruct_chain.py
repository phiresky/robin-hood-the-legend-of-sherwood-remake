"""Bake rigid flail links and the changing two-hand axe carry."""

from pathlib import Path
from shutil import copyfile

import numpy as np
from armfit import unit
from carryfit import subset
from motion_axe import _seat
from motion_john import _twist
from repair_cast import append_track, save, tracks_for, validate
from repair_mounted import _axe, _dimensions, _hand, _put
from scipy.ndimage import gaussian_filter1d, median_filter
from scipy.spatial.transform import Rotation

_GAITS = {
    "RunningUpright",
    "WalkingUpright",
    "WalkingStairs",
    "WalkingAlerted",
    "WalkingStairsAlerted",
}

# The haft is obscured by the elbows and mail during the second half of a
# stride. Pair the frontal and side-on projections of its exposed ends.
_RUN = {
    6: (-20, 41, 7, -0.74, 0.65, -0.19, 0.67, 0.73, 0.11),
    20: (-16, 35, 18, -0.93, 0.23, 0.32, 0.16, 0.94, -0.31),
    22: (-14, 34, 21, -0.90, 0.17, 0.4, 0.06, 0.93, -0.35),
    24: (-13, 33, 23, -0.86, 0.18, 0.49, 0.02, 0.93, -0.37),
    28: (-17, 34, 19, -0.92, 0.17, 0.35, 0.04, 0.97, -0.25),
}


def _trace(name, n):
    run = name == "RunningUpright"
    count = n // 2 if run else n
    rows = []
    for i in range(count):
        k = 2 * i if run else i
        fit = _axe("Scatlock", name, k)
        if run and k in _RUN:
            rows.append(_RUN[k])
        else:
            rows.append(np.concatenate(fit) if fit is not None else np.full(9, np.nan))
    trace = np.asarray(rows)
    ok = np.isfinite(trace).all(1)
    if ok.sum() < count // 2:
        raise ValueError(f"{name}: insufficient blade detections")
    keys = np.arange(count)
    for v in trace.T:
        v[:] = np.interp(keys, keys[ok], v[ok], period=count)
    # Reject isolated shaft votes on an armoured forearm. Keep the two
    # identical source frames at each step of the running cycle together.
    trace[:, 3:] = median_filter(trace[:, 3:], size=(3, 1), mode="wrap")
    trace = gaussian_filter1d(trace, 0.68, axis=0, mode="wrap")
    return trace.repeat(2, 0) if run else trace


def _gait(actor, clip, t):
    bind, h, px = _dimensions(actor, "Scatlock")
    n = len(clip.extras["frames"])
    holds = (10, 26)
    for k, row in enumerate(_trace(clip.name, n)):
        head, axis, edge = row.reshape(3, 3)
        axis = unit(axis)
        edge = unit(edge - (edge @ axis) * axis)
        _put(
            t,
            k,
            "Axe",
            (head - 0.34 * h * px * axis) / px,
            np.stack([edge, axis, np.cross(edge, axis)], 1),
        )
        m = actor.transforms({key: v[k] for key, v in t.items()})
        for side, offset in zip(("Right", "Left"), holds):
            _hand(actor, bind, m, h, t, k, side, (head - offset * axis) / px)
        _seat(actor, t, k, px, holds)
    for side in ("Right", "Left"):
        _twist(actor, t, n, side, h, px)


def _bake_axe(src, dest):
    actor, doc = subset(src, tuple(_GAITS))
    data = bytearray(actor.data)
    raw = {c["name"]: c for c in doc["animations"]}
    for clip in actor.a.animations:
        if clip.name not in _GAITS:
            continue
        tracks = {key: values.copy() for key, values in tracks_for(actor, clip).items()}
        _gait(actor, clip, tracks)
        n = len(clip.extras["frames"])
        for (bone, path), v in tracks.items():
            if bone == "Axe" or bone.endswith(("Arm", "Hand")):
                append_track(
                    doc,
                    data,
                    raw[clip.name],
                    (actor.names[bone], path),
                    validate(v, path, n, clip.extras["loop"]),
                )
    save(dest, doc, data)


def prepare(bank, src, dest):
    src, dest = Path(src), Path(dest)
    if src.resolve() == dest.resolve() or (dest.exists() and src.samefile(dest)):
        raise ValueError("Use a separate output GLB")
    dest.parent.mkdir(parents=True, exist_ok=True)
    if bank == "Scatlock":
        _bake_axe(src, dest)
    elif bank == "WillScarlet":
        _bake_links(src, dest)
    else:
        copyfile(src, dest)
    return dest


# Distances in fractions of the standing height. Leave the last pivot just
# outside the steel ball, whose centre is 0.154 heights from the handle.
_LINKS = np.array([0.030, 0.030, 0.030, 0.030, 0.034])
_NAMES = ("Chain", "FlailLink2", "FlailLink3", "FlailLink4", "FlailHead")


def _ring(h):
    """Oval steel link, with a round cross section and space for its neighbour."""
    import trimesh

    loop = trimesh.creation.torus(
        major_radius=0.013, minor_radius=0.003, major_sections=16, minor_sections=6
    )
    # Stretch only the centreline. Stretching the tube itself would fuse
    # the alternating ends instead of letting the links pass through.
    c = loop.vertices - loop.vertex_normals * 0.003
    loop.vertices = (
        c * np.array([0.009 / 0.013, 0.018 / 0.013, 1])
        + loop.vertex_normals * 0.003
        + [0, 0.015, 0]
    ) * h
    return loop


def _mesh(doc, data, mesh, rgb, material):
    def attribute(values, indices=False):
        a = np.asarray(values, dtype="<u2" if indices else "<f4")
        entry = {
            "bufferView": len(doc["bufferViews"]),
            "componentType": 5123 if indices else 5126,
            "count": len(a),
            "type": "SCALAR" if indices else "VEC3",
            "min": np.atleast_1d(a.min(axis=0)).tolist(),
            "max": np.atleast_1d(a.max(axis=0)).tolist(),
        }
        doc["bufferViews"].append(
            {
                "buffer": 0,
                "byteOffset": len(data),
                "byteLength": a.nbytes,
                "target": 34963 if indices else 34962,
            }
        )
        data.extend(a.tobytes())
        data.extend(bytes(-len(data) % 4))
        doc["accessors"].append(entry)
        return len(doc["accessors"]) - 1

    attrs = {
        "POSITION": attribute(mesh.vertices),
        "NORMAL": attribute(mesh.vertex_normals),
        "COLOR_0": attribute(rgb),
    }
    return {
        "attributes": attrs,
        "indices": attribute(mesh.faces.ravel(), True),
        "material": material,
    }


def _parts(actor, doc, data, h):
    import trimesh

    root = actor.names["Chain"]
    mesh = doc["meshes"][doc["nodes"][root]["mesh"]]
    old = mesh["primitives"][0]
    v = actor.get(old["attributes"]["POSITION"])
    faces = actor.get(old["indices"]).reshape(-1, 3)
    # Remove the old straight rod. The separate spike and ball components
    # do not have a vertex on the proximal end of that cylinder.
    rod = np.unique(faces[(v[faces, 1] < 0.002).any(axis=1)])
    faces = faces[~np.isin(faces, rod).any(axis=1)]
    ids, remap = np.unique(faces.ravel(), return_inverse=True)
    head = trimesh.Trimesh(
        v[ids] - [0, 0.12 * h, 0], remap.reshape(-1, 3), process=False
    )
    if abs(head.bounds.mean(0)[1] - 0.034 * h) > 0.001:
        raise ValueError("Unexpected flail geometry")
    loop = _ring(h)
    color = np.array([0.36, 0.40, 0.45])
    mesh["primitives"] = [
        _mesh(doc, data, loop, np.tile(color, (len(loop.vertices), 1)), old["material"])
    ]
    # The terminal eye turns with the head. All parts are independent
    # rigid scene nodes so the native and sprite palettes agree on scale.
    eye = loop.copy()
    eye.vertices[:, 1] *= 0.55
    head = trimesh.util.concatenate([head, eye])
    colors = np.vstack(
        [
            actor.get(old["attributes"]["COLOR_0"])[ids],
            np.tile(color, (len(eye.vertices), 1)),
        ]
    )
    sphere = _mesh(doc, data, head, colors, old["material"])
    doc["meshes"].append({"name": _NAMES[-1], "primitives": [sphere]})
    nodes = [root]
    for name in _NAMES[1:]:
        idx = (
            len(doc["meshes"]) - 1 if name == _NAMES[-1] else doc["nodes"][root]["mesh"]
        )
        nodes.append(len(doc["nodes"]))
        doc["scenes"][doc.get("scene", 0)]["nodes"].append(nodes[-1])
        doc["nodes"].append({"mesh": idx, "name": name, "scale": [0, 0, 0]})
    return nodes


def _directions(anchor, observed, times, lengths, loop):
    """Fixed-length pendulum with a heavy end mass and a measured tip path."""
    rest = np.cumsum(lengths)
    n = len(anchor)
    out = np.empty((n, len(rest), 3))
    x = anchor[0] + np.outer(rest, observed[0])
    velocity = np.zeros_like(x)
    inverse = np.array([0.0, 6.0, 6.0, 6.0, 6.0, 1.0])
    if n == 1:
        out[0] = observed[0]
        return out
    # Warm up repeating clips from the previous period to carry momentum
    # through the loop seam. The time keys include the final sprite hold.
    for frame in range(-n if loop else 0, n):
        i = frame % n
        direction = np.diff(np.vstack([anchor[i], x]), axis=0)
        direction /= np.maximum(np.linalg.norm(direction, axis=1, keepdims=True), 1e-8)
        # Sparse samples do not reveal the whole arc between keys. Bound
        # drift toward the simulated solution to preserve the measured hit.
        blend = direction - observed[i]
        drift = np.linalg.norm(blend.T @ lengths)
        gain = min(0.38, 0.022 * sum(lengths) / (0.154 * max(drift, 1e-8)))
        keys = observed[i] + gain * blend
        out[i] = keys / np.linalg.norm(keys, axis=1, keepdims=True)
        if frame == n - 1:
            break
        j = (i + 1) % n
        span = times[i + 1] - times[i]
        steps = max(1, int(np.ceil(span * 100)))
        dt = span / steps
        if dt <= 0:
            x = anchor[j] + np.outer(rest, observed[j])
            velocity[:] = 0
            continue
        for s in range(1, steps + 1):
            u = s / steps
            pivot = (1 - u) * anchor[i] + u * anchor[j]
            target = pivot + np.outer(rest, (1 - u) * observed[i] + u * observed[j])
            force = 130 * (target - x)
            force[-1] *= 4
            force[:, 1] -= 9.81
            predicted = x + dt * (velocity + dt * force)
            chain = np.vstack([pivot, predicted])
            # Project distance constraints using inverse mass weighting.
            for _ in range(3):
                for a in range(len(lengths) - 1, -1, -1):
                    delta = chain[a + 1] - chain[a]
                    factor = (1 - lengths[a] / max(np.sqrt(delta @ delta), 1e-10)) / (
                        inverse[a] + inverse[a + 1]
                    )
                    shift = delta * factor
                    chain[a] += inverse[a] * shift
                    chain[a + 1] -= inverse[a + 1] * shift
            for a, length in enumerate(lengths):
                delta = chain[a + 1] - chain[a]
                chain[a + 1] = chain[a] + length * unit(delta)
            velocity = (chain[1:] - x) * (np.exp(-7 * dt) / dt)
            x = chain[1:]
    return out


def _bake_links(src, dest):
    actor, doc = subset(src, ())
    if _NAMES[-1] in actor.names:
        raise ValueError("Flail links already present")
    data = bytearray(actor.data)
    h = np.ptp(actor.skin(actor.transforms())[:, 1])
    nodes = _parts(actor, doc, data, h)
    lengths = _LINKS * h
    for clip in doc["animations"]:
        tracks = {
            c["target"]["path"]: actor.get(clip["samplers"][c["sampler"]]["output"])
            for c in clip["channels"]
            if c["target"]["node"] == nodes[0]
        }
        if "scale" not in tracks or not tracks["scale"].any():
            continue
        n = len(clip["extras"]["frames"])
        loop = clip["extras"]["loop"]
        times = actor.get(clip["samplers"][0]["input"]).ravel().astype(float)
        eye = tracks["translation"][:n].astype(float)
        measured = Rotation.from_quat(tracks["rotation"][:n]).as_matrix()[:, :, 1]
        directions = _directions(eye, measured, times, lengths, loop)
        pos = eye.copy()
        # Transport the first eye's plane through time. Constrain every
        # subsequent eye to be perpendicular to its immediate neighbour
        # even when the chain bends out of the plane of the swing.
        planes = None
        for i, node in enumerate(nodes):
            q = []
            previous = np.array([1.0, 0.0, 0.0])
            for k, axis in enumerate(directions[:, i]):
                if planes is None:
                    if abs(axis @ previous) > 0.999:
                        previous = np.eye(3)[np.argmin(abs(axis))]
                    x = unit(previous - (previous @ axis) * axis)
                else:
                    z = unit(np.cross(planes[k], axis))
                    x = np.cross(axis, z)
                # The ring is unchanged by a half turn about its long axis.
                if x @ previous < 0:
                    x = -x
                previous = x
                q.append(np.stack([x, axis, np.cross(x, axis)], 1))
            planes = np.asarray(q)[:, :, 2]
            for kind, v in (
                ("translation", pos),
                ("rotation", Rotation.from_matrix(q).as_quat()),
                ("scale", tracks["scale"][:n]),
            ):
                values = validate(np.vstack([v, v[-1]]), kind, n, loop)
                append_track(doc, data, clip, (node, kind), values)
            pos += lengths[i] * directions[:, i]
    save(dest, doc, data)
