"""Fit RobinTown's hood and cape to the concealed entrance and bow actions."""

import argparse
from pathlib import Path

import numpy as np

from carryfit import subset
from repair_cast import append_track, save, tracks_for, validate

DROP = "TransitionWaitingCapeWaitingUpright"


def cloth(hood=False, opened=False, fallen=False):
    """Sweep elliptical sections from the hem to the collar or crown.

    Sections use the fitted actor's 32 units per metre. The slit faces +Z.
    The open cape pulls back at the chest for the string and both forearms.
    """
    if hood:
        # Height from head joint, half-width, depth radius, forward shift, half-opening.
        sections = [
            (-4, 9, 7.8, 0, 0.03),
            (-1, 7.6, 7.4, 0, 0.25),
            (3, 6.6, 7.4, 0.4, 0.59),
            (7, 6.6, 7.6, 1, 0.5),
            (9, 6.5, 7.4, 1, 0.24),
            (10, 6.6, 7, 1, 0.001),
            (12, 6.3, 6, 0.1, 0.001),
            (14, 5.2, 5, 0, 0.001),
            (15, 3.8, 3.3, 0, 0.001),
            (15.5, 0.15, 0.15, 0, 0.001),
        ]
    elif fallen:
        sections = [
            (0.4, 10, 8, 0, 0.001),
            (2, 11, 9, 0, 0.001),
            (5, 8, 7, -1, 0.001),
            (9, 9, 6, 0, 0.001),
            (12, 7, 5, 0, 0.001),
            (14, 2, 2, 0, 0.001),
            (14.5, 0.2, 0.2, 0, 0.001),
        ]
    else:
        sections = [
            (0.8, 12.7, 9.5, -0.3, 0.92 if opened else 0.19),
            (6, 12, 8.9, -0.4, 0.94 if opened else 0.06),
            (22, 12.2, 8, -0.4, 1 if opened else 0.008),
            (32, 12.6, 8.5, -0.3, 1.15 if opened else 0.008),
            (39, 12.3, 8.4, 0, 0.97 if opened else 0.008),
            (42, 10, 7.6, 0.3, 0.37 if opened else 0.008),
            (43.8, 6.1, 6, 0.4, 0.01),
        ]
    rows, cols = (22, 41) if hood or fallen else (44, 65)
    h, *profile = np.transpose(sections)
    u, v = np.meshgrid(np.linspace(0, 1, cols), np.linspace(0, 1, rows))
    y = h[0] + (h[-1] - h[0]) * v
    rx, rz, z, gap = (np.interp(y, h, p) for p in profile)
    a = gap + 2 * u * (np.pi - gap)
    # Long folds give way to a gathered yoke across the shoulder blades.
    fold = np.sin(11 * a + 0.65 * np.cos(5 * a + v * 6)) + 0.37 * np.cos(17 * a - 4 * v)
    grain = np.random.default_rng(42).standard_normal(a.shape)
    edge = np.minimum(u, 1 - u) * (cols - 1)
    if hood:
        drape = 0.18 * fold * (1 - v)
        drape += 0.55 * np.exp(-(edge**2)) * (v < 0.76)
    elif fallen:
        drape = (1 - v) * (0.9 * fold + np.cos(2 * y + np.sin(4 * a)))
        y += 1.2 * np.sin(3 * a + v * 4) * v
    else:
        gather = np.sin(y * 1.35 - 7 * np.cos(a)) * np.exp(-(((y - 35) / 8) ** 2))
        drape = (
            0.65 * fold * (1 - 0.95 * v)
            + 0.49 * gather * (0.6 - 0.4 * np.cos(a))
            + 0.11 * grain
            + 0.36 * np.exp(-(edge**2))
        )
        y += 0.36 * fold * (1 - v) ** 3
    x = (rx + drape) * np.sin(a)
    z += (rz + drape) * np.cos(a)
    if hood:
        # Keep the feather under the raised right side of the crown.
        x += np.interp(y, [8, 12, 14, 16], [0, 1.5, 2.3, 1.9])
    elif opened:
        z += 1.0 * (1 - v)
        x *= 1.02 + 0.04 * np.cos(v * 5)
        z += 0.58 * np.sin(4 * v + np.cos(a))
    pos = np.stack([x, y, z], axis=-1).reshape(-1, 3) / 32
    # Subtle raised hem, rolled edge and dark wool in the folds.
    trim = (edge < 1) | (v == 0)
    shade = 1 + 0.21 * drape + 0.12 * grain + 0.31 * trim
    rgb = np.clip(shade.reshape(-1, 1) * np.array([111, 66, 23]) / 255, 0, 1) ** 2.2
    i = np.arange(rows * cols).reshape(rows, cols)[:-1, :-1].ravel()
    triangles = (i[:, None] + [0, 1, cols, 1, cols + 1, cols]).reshape(-1, 3)
    p, q, r = pos[triangles].transpose(1, 0, 2)
    normals = np.zeros_like(pos)
    np.add.at(normals, triangles, np.cross(q - p, r - p)[:, None, :])
    normals /= np.linalg.norm(normals, axis=1, keepdims=True)
    return pos, normals, rgb, triangles


def prop_primitive(doc, binary, geometry):
    def accessor(values, *, index=False, bounds=False):
        data = np.asarray(values, dtype="<u4" if index else "<f4")
        entry = {
            "bufferView": len(doc["bufferViews"]),
            "componentType": 5125 if index else 5126,
            "count": len(data),
            "type": "SCALAR" if index else "VEC3",
        }
        if bounds:
            entry.update(min=data.min(0).tolist(), max=data.max(0).tolist())
        doc["bufferViews"].append(
            {
                "buffer": 0,
                "target": 34963 if index else 34962,
                "byteOffset": len(binary),
                "byteLength": data.nbytes,
            }
        )
        binary.extend(data.tobytes())
        doc["accessors"].append(entry)
        return len(doc["accessors"]) - 1

    pos, normals, rgb, triangles = geometry
    primitive = {
        "attributes": {
            "POSITION": accessor(pos, bounds=True),
            "NORMAL": accessor(normals),
            "COLOR_0": accessor(rgb),
        },
        "indices": accessor(triangles.ravel(), index=True),
        "material": len(doc["materials"]) - 1,
    }
    return primitive


def add_prop(doc, binary, name, geometry):
    primitive = prop_primitive(doc, binary, geometry)
    node = len(doc["nodes"])
    doc["scenes"][doc.get("scene", 0)]["nodes"].append(node)
    doc["nodes"].append({"mesh": len(doc["meshes"]), "scale": [0, 0, 0], "name": name})
    doc["meshes"].append({"primitives": [primitive], "name": name})
    return node


def fit(src, out):
    """Write a separate GLB. Zero default scales keep all ordinary clips unchanged."""
    src, out = Path(src), Path(out)
    if src.resolve() == out.resolve():
        raise ValueError("Use a separate output GLB")
    actor, doc = subset(src, ("",))
    if (
        "Quiver" not in actor.names
        or "Town hood" in actor.names
        or not any(c.name.endswith("Anonymous") for c in actor.a.animations)
    ):
        raise ValueError("Expected RobinTown without a fitted hood")
    binary = bytearray(actor.data)
    doc["materials"].append(
        {
            "name": "Russet wool",
            "doubleSided": True,
            "pbrMetallicRoughness": {"metallicFactor": 0, "roughnessFactor": 1},
        }
    )
    hood = add_prop(doc, binary, "Town hood", cloth(hood=True))
    closed = add_prop(doc, binary, "Fastened cape", cloth())
    opened = add_prop(doc, binary, "Open cape", cloth(opened=True))
    fallen = add_prop(doc, binary, "Discarded cape", cloth(fallen=True))
    for clip, raw in zip(actor.a.animations, doc["animations"], strict=True):
        action = clip.name
        if not (action.endswith("Anonymous") or action in ("WaitingCape", DROP)):
            continue
        tracks = tracks_for(actor, clip)
        n = len(clip.extras["frames"])
        values = {}
        for node in (hood, closed, opened, fallen):
            for path in ("scale", "translation"):
                values[node, path] = np.zeros((n + 1, 3))
        for k in range(n):
            world = actor.transforms({key: t[k] for key, t in tracks.items()})
            head = world[actor.names["Head"], :3, 3]
            values[hood, "translation"][k] = head
            fastened = (
                action == "WaitingCape"
                or (action in (DROP, "TransitionEquipBowAnonymous") and k == 0)
                or (action == "TransitionUnequipBowAnonymous" and k == n - 1)
            )
            if action != DROP or k == 0:
                values[hood, "scale"][k] = 1
            if fastened:
                values[closed, "scale"][k] = 1
            elif action == DROP:
                # Slips off the shoulders, bunches behind the feet and disappears.
                if k == 1:
                    values[opened, "scale"][k] = 1
                elif k == 2:
                    values[opened, "scale"][k] = (0.89, 0.81, 1.12)
                    values[opened, "translation"][k, 2] = -5 / 32
                elif k == 3:
                    values[fallen, "scale"][k] = 1
                    values[fallen, "translation"][k, 2] = -10 / 32
            else:
                values[opened, "scale"][k] = [0.98, 1, 0.99]
                values[opened, "translation"][k, 0] = -1 / 32
            if action != DROP or k < 2:
                for prop in (
                    "Sword",
                    "Scabbard",
                    "Quiver",
                    "Bow",
                    "Upper string",
                    "Lower string",
                ):
                    if prop in ("Bow", "Upper string", "Lower string") and not (
                        fastened
                        or action == DROP
                        or (action == "TransitionEquipBowAnonymous" and k < 3)
                        or (action == "TransitionUnequipBowAnonymous" and k >= 4)
                    ):
                        continue
                    target = actor.names[prop], "scale"
                    if target not in values:
                        values[target] = tracks[prop, "scale"].copy()
                    values[target][k] = 0
        for target, keys in values.items():
            if target[0] >= hood and not keys.any():
                continue
            append_track(
                doc,
                binary,
                raw,
                target,
                validate(keys, target[1], n, clip.extras["loop"]),
            )
        # A visible garment swap should not shrink the cloth through the body.
        for channel in raw["channels"]:
            target = channel["target"]
            if target["path"] == "scale" and (target["node"], "scale") in values:
                raw["samplers"][channel["sampler"]]["interpolation"] = "STEP"
    save(out, doc, binary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    fit(args.src, args.out)
