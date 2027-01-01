"""Restore Soldier B's steel, dark plate and brass across the six uniforms.

Use the articulated bank with separate albedos and shared metal and normal
maps. Texture work describes the materials. Small-scale contrast is stored
separately for the sprite rasterizer.
"""

import argparse
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops
from scipy.interpolate import PchipInterpolator
from scipy.ndimage import maximum_filter
from scripts.third_person.actors import Model, material_index, variant_names

from forest_palette import append
from merge_poses import write_glb
from reconstruct_color import _projector
from restore_body import base_color, body, compile_views

# Display-space RGB multipliers in the renderer's byte units (128 is neutral).
# One column per uniform, B00 through B05. Entries are shared across both
# sides of the body, every viewing angle and every animation.
# fmt: off
SPRITE = {
    "helm": ((105, 108, 106), (105, 108, 104), (109, 114, 106), (123, 131, 132), (113, 116, 115), (96, 95, 91)),
    "arms": ((111, 116, 118), (114, 116, 106), (116, 123, 108), (99, 96, 93), (79, 83, 87), (110, 113, 110)),
    "cuirass": ((116, 123, 123), (124, 125, 114), (127, 128, 110), (105, 99, 96), (93, 95, 99), (110, 110, 104)),
    "knees": ((116, 116, 106), (118, 119, 104), (120, 122, 104), (101, 104, 92), (83, 86, 82), (118, 119, 113)),
    "shins": ((148, 154, 147), (152, 155, 137), (159, 157, 133), (148, 156, 150), (132, 146, 151), (151, 156, 157)),
    "feet": ((136, 137, 124), (138, 138, 119), (143, 142, 118), (124, 127, 120), (113, 118, 111), (145, 146, 147)),
    "collar": ((111, 114, 118), (116, 120, 132), (116, 115, 128), (113, 124, 124), (88, 96, 100), (104, 105, 102)),
    "coat": ((124, 128, 131), (128, 131, 119), (128, 131, 123), (128, 122, 122), (78, 79, 83), (116, 120, 113)),
    "hem": ((110, 124, 136), (123, 114, 78), (123, 97, 74), (104, 72, 69), (86, 86, 87), (99, 108, 68)),
}
# fmt: on


def uniform_maps(model):
    doc = model.doc
    if variant_names(doc, "Soldier B") != [f"Soldier B{i:02}" for i in range(6)]:
        raise ValueError("Expected the six Soldier B uniforms in order")
    p = body(model)
    if any(key.startswith("_SPRITE_TINT") for key in p["attributes"]):
        raise ValueError("The greatsword body already has a sprite palette")
    indices = [material_index(doc, p, i) for i in range(6)]
    if indices[0] != p["material"]:
        raise ValueError("Expected B00 as the default")
    colors = [base_color(model, i) for i in indices]
    surfaces = set()
    for i in indices:
        mat = doc["materials"][i]
        if "spriteTintSlot" in mat.get("extras", {}):
            raise ValueError("Uniform already has a sprite palette")
        slot = mat["pbrMetallicRoughness"]["metallicRoughnessTexture"]
        if slot.get("texCoord", 0) != 0:
            raise ValueError("Expected the first UV set for the metal map")
        surfaces.add(doc["textures"][slot["index"]]["source"])
    if len(surfaces) != 1 or len({c["bufferView"] for c in colors}) != 6:
        raise ValueError("Expected independent uniforms and shared plate mask")
    plate = doc["images"][surfaces.pop()]
    if any(c["bufferView"] == plate["bufferView"] for c in colors):
        raise ValueError("A uniform shares the metal map")
    return indices, colors, plate


def lining(xyz, uv, faces, size):
    """Locate the skirt on the UV atlas so the black dye misses the belt."""
    side = 1024
    field = np.zeros((side, side, 4), "f")
    uv = np.ascontiguousarray(uv, "f")
    xyz = np.ascontiguousarray(xyz, "f")
    tri = np.ascontiguousarray(faces.reshape(-1, 3), "i")
    if len(uv) != len(xyz) or tri.min() < 0 or tri.max() >= len(uv):
        raise ValueError("Invalid skirt UVs or triangles")
    _projector().transfer_uv(
        len(tri),
        tri.ctypes.data,
        uv.ctypes.data,
        xyz.ctypes.data,
        side,
        side,
        field.ctypes.data,
    )
    x, y, _ = (field[:, :, :3] / np.maximum(1, field[:, :, 3:])).transpose(2, 0, 1)
    strip = (y > 19.65) & (y < 25.35) & (abs(x) < 10.3)
    if not strip.any():
        raise ValueError("Could not locate the lower edge of the skirt")
    pad = maximum_filter(strip, 7)
    return Image.fromarray(pad.astype("u1") * 255).resize(
        size, Image.Resampling.BILINEAR
    )


def finish(own, steel, metal, slot, hem=None):
    """Keep dry leather and dyed cloth out of the plate exposure curve."""
    if slot not in range(6) or not (own.size == steel.size == metal.size):
        raise ValueError("Invalid uniform or mismatched surface maps")
    t = np.arange(256)
    # Keep black visor holes and bright rivets. Recover detail between them.
    x = np.array([0, 5, 12, 24, 32, 48, 68, 100, 135, 170, 225, 255])
    y = np.array([0, 5, 17, 47, 69, 95, 122, 157, 185, 207, 235, 255])
    exposure = (0.84, 0.84, 0.84, 0.15, 0, 0.75)[slot]
    curve = PchipInterpolator(x, x + (y - x) * exposure)(t)
    a = np.clip((t - 118) / 100, 0, 1)
    mask = metal.point(np.rint(a * a * (3 - 2 * a) * 255).tolist())
    if slot < 4:
        plate = steel.point(curve.round().astype(int).tolist() * 3)
        if slot == 3:
            plate = Image.blend(plate, own, 0.29)
    else:
        color = (1.12, 1.0, 0.826) if slot == 5 else (0.91, 0.92, 0.9)
        lut = np.concatenate([curve * c for c in color]).round().clip(0, 255)
        plate = (steel if slot == 5 else own).point(lut.astype(int).tolist())
    result = Image.composite(plate, own, mask)
    if slot == 4:
        if hem is None or hem.size != own.size:
            raise ValueError("Expected the B04 skirt mask")
        fabric = metal.point(
            ((1 - np.clip((t - 50) / 100, 0, 1)) * 255).round().tolist()
        )
        dye = PchipInterpolator(
            [0, 24, 55, 96, 152, 214, 255], [0, 24, 43, 53, 60, 67, 75]
        )(t)
        charcoal = result.point(dye.round().astype(int).tolist() * 3)
        result = Image.composite(charcoal, result, ImageChops.multiply(hem, fabric))
    return result


def regions(joints, xyz, metal):
    """Assign a garment once, in the unposed body and its own material map."""
    group = np.array([v.removeprefix("Left").removeprefix("Right") for v in joints])
    x, y, _ = xyz.T
    plate = metal >= 151
    arm = np.isin(group, ["Arm", "ForeArm"])
    leg = np.isin(group, ["Leg", "Foot", "ToeBase"]) | ((group == "UpLeg") & (y < 23))
    labels = np.full(len(x), "neutral", dtype=object)
    labels[(y > 41) & ~arm & ~plate] = "collar"
    labels[(y >= 21) & (y <= 30.8) & (abs(x) < 10.3) & ~plate] = "coat"
    labels[(y > 19.5) & (y < 24.3) & (abs(x) < 10) & (metal < 120)] = "hem"
    labels[plate] = "cuirass"
    labels[plate & leg] = "shins"
    labels[plate & leg & (y < 5)] = "feet"
    labels[plate & (y < 24) & (y > 16)] = "knees"
    labels[plate & (arm | (group == "Shoulder"))] = "arms"
    # This bank has a closed great helm. Leave any nonmetal neck, hand
    # and finger surfaces at neutral even when they lie beside the collar.
    head = np.isin(group, ["Head", "head_end", "headfront", "neck"])
    labels[head] = "neutral"
    labels[head & plate] = "helm"
    labels[np.char.startswith(group, "Curl") | (group == "Hand")] = "neutral"
    return labels


def gain(labels, slot):
    if slot not in range(6):
        raise ValueError("Unknown greatsword uniform")
    tint = np.ones((len(labels), 3))
    for label, values in SPRITE.items():
        tint[labels == label] = np.asarray(values[slot]) / 128
    return tint


def build(src, dst):
    if dst.resolve() == src.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the original uniforms intact")
    model = Model(src)
    doc = model.doc
    indices, colors, plate = uniform_maps(model)
    primitive = body(model)
    attr = primitive["attributes"]
    v = model.get(attr["POSITION"])
    uv = model.get(attr["TEXCOORD_0"])
    if v.shape != (33946, 3) or not np.isclose(np.ptp(v[:, 1]), 1.78):
        raise ValueError("Expected the restored Soldier B body")
    xyz = v * (57 / 1.78)
    j = model.get(attr["JOINTS_0"])
    w = model.get(attr["WEIGHTS_0"])
    names = np.array([model.nodes[i]["name"] for i in model.skin["joints"]])
    joints = names[j[np.arange(len(w)), w.argmax(1)]]

    def read(record):
        with Image.open(BytesIO(model.view(record["bufferView"]))) as pic:
            return pic.convert("RGB")

    metal = read(plate).getchannel("B")
    steel = read(colors[0])
    u, v = (uv * metal.size).astype(int).T
    values = np.asarray(metal)[v % metal.height, u % metal.width]
    labels = regions(joints, xyz, values)
    trim = lining(xyz, uv, model.get(primitive["indices"]), metal.size)
    edits = {}
    for slot, rec in enumerate(colors):
        if rec["mimeType"] != "image/jpeg":
            raise ValueError("Expected the six original JPEG base colors")
        out = BytesIO()
        pic = finish(read(rec) if slot else steel, steel, metal, slot, trim)
        pic.save(out, "JPEG", quality=95, subsampling=0)
        edits[rec["bufferView"]] = out.getvalue()
    data = compile_views(model, edits)
    for slot, index in enumerate(indices):
        if slot:
            doc["materials"][index].setdefault("extras", {})["spriteTintSlot"] = slot
        append(doc, data, primitive, gain(labels, slot), slot=slot or None)
    dst.parent.mkdir(parents=True, exist_ok=True)
    write_glb(dst, doc, data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
