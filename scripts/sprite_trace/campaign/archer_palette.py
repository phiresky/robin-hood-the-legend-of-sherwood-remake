"""Color the six Archer uniforms and fit an open, leather-bound quiver."""

import argparse
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image
from PIL import ImageChops as ops
from scipy.ndimage import distance_transform_edt
from scripts.third_person.actors import Model

import archer_quiver
from forest_palette import append
from merge_poses import write_glb
from reconstruct_color import _projector
from restore_body import body, compile_views, uniform_maps

# Column order follows the six numbered uniforms. 128 leaves a channel unchanged.
# fmt: off
SPRITE = {
    "helm": ((133, 124, 101), (126, 124, 127), (127, 125, 125), (121, 119, 106), (152, 146, 127), (143, 128, 93)),
    "hood": ((93, 106, 125), (94, 94, 80), (96, 95, 78), (76, 72, 78), (68, 67, 69), (99, 108, 108)),
    "sleeve": ((108, 112, 115), (120, 110, 82), (117, 106, 103), (125, 78, 80), (119, 116, 105), (108, 109, 96)),
    "coat": ((150, 177, 175), (146, 151, 77), (150, 153, 78), (104, 96, 93), (92, 83, 91), (152, 153, 154)),
    "trim": ((104, 111, 121), (111, 121, 81), (115, 115, 77), (92, 75, 79), (66, 66, 75), (119, 119, 101)),
    "hose": ((136, 132, 135), (137, 137, 86), (130, 137, 120), (149, 77, 78), (148, 153, 137), (127, 128, 104)),
    "boot": ((112, 122, 129), (161, 173, 86), (174, 182, 88), (134, 116, 93), (103, 106, 111), (154, 156, 140)),
}
# fmt: on


def pigment(labels, slot):
    if slot not in range(6):
        raise ValueError("Unknown Archer uniform")
    gains = np.ones((len(labels), 3))
    for label, colors in SPRITE.items():
        gains[labels == label] = np.array(colors[slot]) / 128
    return gains


def zones(joints, xyz, rgb, metal):
    """Distinguish the shared sleeve and hose patterns using the pale blue uniform."""
    group = np.array([v.removeprefix("Left").removeprefix("Right") for v in joints])
    x, y, _ = xyz.T
    r, g, b = rgb.astype(float).T
    skin = np.isin(
        group, ("Hand", "Head", "neck", "head_end", "headfront")
    ) | np.char.startswith(group, "Curl")
    white = (b > r * 1.1) & (g > r * 1.07) & (b > 58.0)
    sleeve = (y > 28) & (abs(x) > 5.0) & white
    hose = (y < 26) & white
    labels = np.full(len(x), "coat", dtype=object)
    labels[y < 14.0] = "boot"
    labels[(y >= 41.4) & (y < 50.5)] = "hood"
    labels[sleeve] = "sleeve"
    labels[hose] = "hose"
    labels[(labels == "coat") & (r > 1.8 * b) & (r > 78)] = "trim"
    labels[skin] = "skin"
    labels[(group == "Head") & (metal > 110) & (y > 50)] = "helm"
    return labels


def atlas(xyz, uv, faces, size):
    """Project the bind pose onto the shared UVs to protect hands and faces.

    Preserve the darker belt across the waist and the lacing at the front.
    Keep the dye away from the head, fingers and inside of the collar.
    """
    side = 1536
    field = np.zeros((side, side, 4), "f")
    uv = np.ascontiguousarray(uv, "f")
    xyz = np.ascontiguousarray(xyz, "f")
    tri = np.ascontiguousarray(faces.reshape(-1, 3), "i")
    if (
        xyz.shape != (len(uv), 3)
        or uv.shape != (len(uv), 2)
        or not len(tri)
        or tri.min() < 0
        or tri.max() >= len(uv)
    ):
        raise ValueError("Invalid garment UVs or triangles")
    _projector().transfer_uv(
        len(tri),
        tri.ctypes.data,
        uv.ctypes.data,
        xyz.ctypes.data,
        side,
        side,
        field.ctypes.data,
    )
    mapped = field[:, :, 3] > 0
    pos = field[:, :, :3] / np.maximum(1, field[:, :, 3:])
    dist, indices = distance_transform_edt(~mapped, return_indices=True)
    pad = (~mapped) & (dist <= 4)
    pos[pad] = pos[tuple(indices[:, pad])]
    x, y, z = pos.transpose(2, 0, 1)

    def ramp(v, a, b):
        u = ((v - a) / (b - a)).clip(0, 1)
        return u * u * (3 - 2 * u)

    def mask(u):
        if not (u > 0.9).any():
            raise ValueError("Could not locate Archer clothing")
        return Image.fromarray((u * 255).round().astype("u1")).resize(
            size, Image.Resampling.BILINEAR
        )

    clothing = mapped | pad
    low = clothing * ramp(y, 13.0, 12.0)
    upper = ramp(abs(x), 8.65, 7.6) * ramp(y, 21.0, 22.6) * ramp(y, 47.0, 45.6)
    belt = ramp(y, 31.0, 32.6) * ramp(y, 35.65, 34.2)
    mid = (
        upper
        * ramp(y, 45.0, 41.8)
        * (1.0 - 0.86 * belt)
        * (
            1.0
            - 0.48
            * (1.0 - ramp(abs(x), 0.55, 1.5))
            * ramp(z, 2.0, 4.0)
            * ramp(y, 32.0, 35.0)
        )
    )
    collar = upper * ramp(y, 40.0, 43.0)
    sleeves = ramp(abs(x), 5.0, 7.5) * ramp(y, 30.65, 32.2) * ramp(y, 45.0, 42.0)
    hose = clothing * ramp(y, 11.0, 13.0) * ramp(y, 26.0, 23.0)
    return mask(low), mask(mid), mask(collar), mask(np.maximum(hose, sleeves))


def tone(image, gains, mapping):
    pix = np.arange(256)
    value = np.interp(pix, *zip(*mapping))
    gray = image.convert("L")
    return Image.merge(
        "RGB", [gray.point(np.clip(value * f, 0, 255).round().tolist()) for f in gains]
    )


def dye(own, neutral, slot, masks):
    """Restore the cool leather coats without turning the trim the same color."""
    if slot not in range(6):
        raise ValueError("Unknown Archer uniform")
    if slot not in (0, 5):
        return own
    low, mid, collar, linen = masks
    if any(v.size != own.size for v in (neutral, *masks)):
        raise ValueError("Mismatched surface maps")

    def band(im, x, y):
        return im.point(
            (((np.arange(256) - x) / (y - x)).clip(0, 1) * 255.0).round().tolist()
        )

    r, _, b = neutral.split()
    cool = band(ops.subtract(b, r), 3, 29)
    hide = ops.invert(cool)
    trim = ops.multiply(band(r, 57, 140), band(ops.subtract(r, b), 17, 70))
    weight = ops.invert(trim.point([round(j * 0.85) for j in range(256)]))
    mid = ops.multiply(mid, ops.multiply(hide, weight))
    coat = tone(
        own,
        (0.57, 0.86, 1.23) if slot == 0 else (0.65, 0.98, 0.79),
        [(0, 0), (18, 20), (35, 52), (55, 78), (82, 102), (170, 159), (255, 237)],
    )
    out = Image.composite(coat, own, mid)
    hood = tone(
        own,
        (1.02, 1.01, 0.92) if slot == 0 else (0.92, 1.0, 0.85),
        [(0, 0), (80, 70), (145, 131), (255, 239)],
    )
    out = Image.composite(Image.blend(own, hood, 0.71), out, ops.multiply(collar, hide))
    boot = tone(
        own,
        (0.63, 0.78, 1.0) if slot == 0 else (0.72, 0.86, 0.72),
        [(0, 0), (38, 32), (95, 61), (153, 86), (255, 187)],
    )
    out = Image.composite(boot, out, ops.multiply(low, hide))
    if slot == 0:
        cloth = tone(own, (0.967, 1.0, 1.02), [(0, 0), (178, 177), (255, 255)])
        out = Image.composite(
            Image.blend(own, cloth, 0.6), out, ops.multiply(linen, cool)
        )
    return out


def build(src, dst):
    if dst.resolve() == src.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the fitted Archer intact")
    model = Model(src)
    doc = model.doc
    indices, colors, orm = uniform_maps(model, "Archer")
    prim = body(model)
    attr = prim["attributes"]
    v = model.get(attr["POSITION"])
    if v.shape != (33762, 3) or not np.isclose(np.ptp(v[:, 1]), 1.78):
        raise ValueError("Expected the restored Archer")
    xyz = v * (57 / 1.78)
    uv = model.get(attr["TEXCOORD_0"])
    w = model.get(attr["WEIGHTS_0"])
    j = model.get(attr["JOINTS_0"])
    names = np.array([model.nodes[i]["name"] for i in model.skin["joints"]])
    joints = names[j[np.arange(len(w)), w.argmax(1)]]

    def read(record):
        with Image.open(BytesIO(model.view(record["bufferView"]))) as pic:
            return pic.convert("RGB")

    neutral = read(colors[0])
    metal = read(orm).getchannel("B")
    if metal.size != neutral.size:
        raise ValueError("Mismatched surface maps")
    u, v = (uv * neutral.size).astype(int).T
    lookup = v % neutral.height, u % neutral.width
    labels = zones(joints, xyz, np.asarray(neutral)[lookup], np.asarray(metal)[lookup])
    masks = atlas(xyz, uv, model.get(prim["indices"]), neutral.size)
    edits = {}
    for slot in (0, 5):
        rec = colors[slot]
        if rec["mimeType"] != "image/jpeg":
            raise ValueError("Expected JPEG albedos")
        pic = dye(read(rec) if slot else neutral, neutral, slot, masks)
        out = BytesIO()
        pic.save(out, "JPEG", quality=95, subsampling=0)
        edits[rec["bufferView"]] = out.getvalue()
    archer_quiver.replace(model, edits)
    data = compile_views(model, edits)
    for slot, index in enumerate(indices):
        if slot:
            doc["materials"][index].setdefault("extras", {})["spriteTintSlot"] = slot
        append(doc, data, prim, pigment(labels, slot), slot=slot or None)
    dst.parent.mkdir(parents=True, exist_ok=True)
    write_glb(dst, doc, data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
