"""Append fitted actions to an articulated review model on their native clocks."""

from pathlib import Path

import numpy as np
from scripts.third_person.actors import Model

from carryfit import subset
from repair_cast import append_track
from sprite_clock import game_keys


def actions(path, names):
    """Use only the original action metadata and key times, never donor poses."""
    bank = Model(Path(path))
    found = {}
    for c in bank.doc["animations"]:
        name = c["name"]
        if name not in names:
            continue
        if name in found:
            raise ValueError(f"{name} has two source clips")
        inputs = {s["input"] for s in c["samplers"]}
        if len(inputs) != 1:
            raise ValueError(f"{name} needs a common source clock")
        times = bank.get(inputs.pop()).ravel()
        extras = c["extras"]
        found[name] = (extras, times[game_keys(extras, times)])
    missing = set(names) - found.keys()
    if missing:
        raise ValueError(f"Missing action metadata for {sorted(missing)}")
    return found


def prepare(src, bank, dst, names):
    """Load the articulated preview and its additional native action clocks."""
    if any(
        dst.resolve() == p.resolve() or (dst.exists() and dst.samefile(p))
        for p in (src, bank)
    ):
        raise ValueError("Keep the preview and full motion bank intact")
    sources = actions(bank, names)
    actor, doc = subset(src, ())
    return actor, doc, {c["name"]: c for c in doc["animations"]}, sources


def translated(key, values, offset):
    """Move a whole pose without changing registered pixel coordinates."""
    node, kind = key
    loose = {"SpriteOrigin", "Staff", "Bow", "Top string", "Bottom string"}
    if kind != "translation" or node not in loose | {"Hips"}:
        return values
    # Keep one binary grid for the marker, loose equipment and hip root.
    # It survives float32 storage in both metres and rig centimetres.
    step = np.rint(offset * 2**18) / 2**18
    return values.astype("<f4") + step * (100 if node == "Hips" else 1)


def samples(values, kind, n, copied=slice(0)):
    """Preserve the join to the next action at the closing timestamp."""
    size = {"rotation": 4, "translation": 3, "scale": 3}[kind]
    x = np.asarray(values, dtype="<f4").copy()
    if x.shape != (n, size) or not np.isfinite(x).all():
        raise ValueError(f"Invalid {kind} samples for {n} timestamps")
    if kind == "rotation":
        lengths = np.linalg.norm(x, axis=1)
        if not np.allclose(lengths, 1, atol=0.0005):
            raise ValueError("Non-unit joint rotation")
        # A second normalization of an exported joint can change a pixel
        # at a shared action boundary. Preserve the source float32 values.
        if np.any(np.abs(lengths[copied] - 1) > 2 * np.finfo(x.dtype).eps):
            raise ValueError("Copied joint rotation is not normalized")
        lengths[copied] = 1
        x /= lengths[:, None]
        flip = (x[:-1] * x[1:]).sum(1) < 0
        x[1:] *= np.where(np.cumsum(flip) % 2, -1, 1)[:, None]
    return x


def require_new(doc, name, extras):
    if any(
        c["name"] == name or c["extras"]["actionId"] == extras["actionId"]
        for c in doc["animations"]
    ):
        raise ValueError(f"{name} conflicts with an existing action")


def share(doc, name, source, clip, original):
    """Reuse the accessors of a verified duplicate while retaining its action ID."""
    extras, native = source
    other, times = original
    require_new(doc, name, extras)
    if (
        not any(c is clip for c in doc["animations"])
        or clip["extras"] != other
        or extras != {**other, "actionId": extras["actionId"]}
        or not np.array_equal(native, times)
    ):
        raise ValueError(f"{name} cannot share these tracks")
    doc["animations"].append({**clip, "name": name, "extras": extras})


def append(doc, binary, name, source, times, tracks, *, copied=slice(0)):
    extras, native = source
    times = np.asarray(times, dtype="<f4")
    if (
        times.ndim != 1
        or not np.isfinite(times).all()
        or not np.array_equal(times[game_keys(extras, times)], native)
    ):
        raise ValueError(f"{name} lost a native timestamp")
    if not tracks:
        raise ValueError(f"No tracks for {name}")
    require_new(doc, name, extras)
    nodes = {v["name"]: i for i, v in enumerate(doc["nodes"]) if "name" in v}
    clock = len(doc["accessors"])
    doc["accessors"].append(
        {
            "bufferView": len(doc["bufferViews"]),
            "componentType": 5126,
            "type": "SCALAR",
            "count": len(times),
            "min": [float(times[0])],
            "max": [float(times[-1])],
        }
    )
    doc["bufferViews"].append(
        {"buffer": 0, "byteOffset": len(binary), "byteLength": times.nbytes}
    )
    binary.extend(times.tobytes())
    # append_track uses the first sampler's clock for the following channels.
    first, kind = next(iter(tracks))
    clip = {
        "name": name,
        "extras": extras,
        "samplers": [{"input": clock, "interpolation": "LINEAR"}],
        "channels": [{"sampler": 0, "target": {"node": nodes[first], "path": kind}}],
    }
    for (node, kind), values in tracks.items():
        v = samples(values, kind, len(times), copied)
        if extras["loop"]:
            end = -v[-1] if kind == "rotation" and v[0] @ v[-1] < 0 else v[-1]
            if not np.allclose(v[0], end, rtol=0, atol=1e-6):
                raise ValueError(f"{name} has an open {kind} loop at {node}")
        append_track(doc, binary, clip, (nodes[node], kind), v)
    doc["animations"].append(clip)
