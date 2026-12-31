"""Give Robin a sprite palette without recoloring his full-size materials."""

import argparse
from pathlib import Path

import numpy as np

from carryfit import subset
from fastbake import tint_attribute
from halberd import prop_scale
from repair_cast import save

ATTRIBUTE = tint_attribute()
EQUIPMENT = {
    "Quiver and arrows": (0.83, 1.02, 1.03),
    "Staff": (1.0, 1.12, 1.23),
    "Bow": (1.04, 1.2, 1.22),
}

# The same ramp is attached to each leg in the bind pose, in game pixels.
# No dependence on stance, facing or camera height.
HOSE = (
    (6, 0.72, 0.78, 0.74),
    (10, 0.79, 0.86, 0.81),
    (17, 1.0, 1.065, 1.05),
    (25, 1.03, 1.065, 1.05),
)


def garment(name):
    if name in ("Head", "head_end", "headfront", "neck"):
        return "head"
    if "Hand" in name or "Curl" in name or "Grasp" in name:
        return "hand"
    if "ForeArm" in name:
        return "wrist"
    if "Arm" in name:
        return "sleeve"
    if "Leg" in name:
        return "hose"
    if "Foot" in name or "Toe" in name:
        return "boot"
    if name in ("Hips", "Spine", "Spine01", "Spine02", "LeftShoulder", "RightShoulder"):
        return "tunic"
    raise ValueError(f"Unknown garment at joint {name!r}")


def palette(parts, xyz, rgb):
    """Split overlapping garments by their fabric color and bind position."""
    y, z = xyz[:, 1:].T
    r, g, _ = rgb.T
    green = g > r * 1.04
    gain = np.ones_like(xyz, dtype=float)
    # Leave skin and hair alone. Do not assign the whole head the hat color.
    head = parts == "head"
    gain[head & green] = (1.0, 0.945, 0.84)
    gain[head & (g < r * 0.42) & (r > 137)] = (1.07, 0.75, 0.72)
    gain[parts == "hand"] = (1.14, 1.52, 1.60)
    wrist = parts == "wrist"
    sleeve = parts == "sleeve"
    gain[wrist] = (0.89, 1.0, 0.76)
    gain[sleeve] = (0.965, 1.115, 1.09)
    gain[green & (wrist | (sleeve & (y < 42.1)))] = (1.125, 1.235, 1.14)

    tunic = parts == "tunic"
    back = np.clip(0.5 - z[tunic, None] / 4, 0.0, 1.0)
    gain[tunic] = (1 - back) * (0.775, 0.9, 0.8) + back * (0.91, 1.065, 0.975)
    leg = parts == "hose"
    h, *channels = np.array(HOSE).T
    gain[leg] = np.column_stack([np.interp(y[leg], h, c) for c in channels])
    gain[green & ((tunic & (y < 35.1)) | (leg & (y > 25)))] = (0.95, 1.04, 1.06)
    gain[(parts == "boot") | (leg & ~green & (y < 10))] = (0.7, 0.67, 0.62)
    return gain


def samples(actor, bank):
    """Classify clothing once, using the unposed body and its own UV map."""
    slot = actor.j[np.arange(len(actor.j)), actor.w.argmax(axis=1)]
    names = np.array([actor.nodes[i].name for i in actor.ids])
    xyz = actor.skin(actor.transforms()) * prop_scale(actor, bank)
    image = np.asarray(actor.pic)
    u, v = (actor.uv * actor.pic.size).astype(int).T
    rgb = image[v % image.shape[0], u % image.shape[1]].astype(float)
    return names[slot], xyz, rgb


def costume(actor):
    if actor.v.shape != (34284, 3) or "Quiver clasp" not in actor.names:
        raise ValueError("Expected the articulated Robin preview")
    names, xyz, rgb = samples(actor, "RobinHood")
    unique, index = np.unique(names, return_inverse=True)
    parts = np.array([garment(name) for name in unique])
    return palette(parts[index], xyz, rgb)


def append(doc, binary, primitive, gain, *, slot=None):
    attrs = primitive["attributes"]
    key = tint_attribute(slot)
    if key in attrs:
        raise ValueError("This primitive already has a sprite tint")
    count = doc["accessors"][attrs["POSITION"]]["count"]
    rgb = np.broadcast_to(gain, (count, 3))
    if not np.isfinite(rgb).all() or rgb.min() < 0.5 or rgb.max() > 1.75:
        raise ValueError("Sprite gain outside the costume palette range")
    # Four bytes also keep the vertex stride aligned. The reserved fourth
    # channel is opaque. Only surface color can change.
    data = np.full((count, 4), 255, dtype="u1")
    data[:, :3] = np.rint(128 * rgb)
    attrs[key] = len(doc["accessors"])
    doc["accessors"].append(
        {
            "bufferView": len(doc["bufferViews"]),
            "type": "VEC4",
            "componentType": 5121,
            "count": count,
        }
    )
    doc["bufferViews"].append(
        {
            "buffer": 0,
            "byteOffset": len(binary),
            "byteLength": data.nbytes,
            "target": 34962,
        }
    )
    binary.extend(data.tobytes())


def paint(src, dst, clothing, equipment):
    if src.resolve() == dst.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the full-size input intact")
    actor, doc = subset(src, ())
    binary = bytearray(actor.data)
    append(doc, binary, doc["meshes"][0]["primitives"][0], clothing(actor))
    pending = dict(equipment)
    for mesh in doc["meshes"]:
        for primitive in mesh["primitives"]:
            name = doc["materials"][primitive["material"]].get("name")
            if name in equipment:
                if name not in pending:
                    raise ValueError(f"Ambiguous material {name!r}")
                append(doc, binary, primitive, pending.pop(name))
    if pending:
        raise ValueError(f"Missing equipment {sorted(pending)}")
    save(dst, doc, binary)


def build(src, dst):
    paint(src, dst, costume, EQUIPMENT)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
