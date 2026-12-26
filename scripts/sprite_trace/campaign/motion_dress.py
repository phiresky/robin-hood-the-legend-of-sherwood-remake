"""Match Marianne's wedding gown to its white sprite palette."""

from io import BytesIO
from pathlib import Path
from shutil import copyfile

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from carryfit import subset
from repair_cast import save


def cloth_region(actor):
    """Protect the face, hair, neckline, hands and shoes, including island borders."""
    x, y, z = actor.v.T
    protected = (
        ((y > 1.30) & (z > -0.035))
        | ((np.abs(x) > 0.255) & (y > 0.72))
        | ((y < 0.15) & (np.abs(x) < 0.18) & (z > -0.15))
    )
    mask = Image.new("L", actor.pic.size)
    draw = ImageDraw.Draw(mask)
    triangles = (actor.uv * np.array(mask.size)).astype(int)[actor.faces]
    forbidden = protected[actor.faces].any(1)
    for skip in (False, True):
        for points in triangles[forbidden == skip].reshape(-1, 6).tolist():
            draw.polygon(points, fill=0 if skip else 255)
            draw.line(points + points[:2], fill=0 if skip else 255, width=18)
    return np.minimum(
        np.asarray(mask), np.asarray(mask.filter(ImageFilter.GaussianBlur(radius=6)))
    )


def gown(actor):
    region = cloth_region(actor).astype("f") / 255
    pixels = np.array(actor.pic)
    # Native cloth is cool white. Keep gold embroidery, velvet, and deep
    # creases by rolling the correction off into higher chroma and shadows.
    for y in range(0, len(pixels), 128):
        tile = pixels[y : y + 128]
        rgb = tile.astype("f")
        value = rgb.mean(2)
        amount = (
            region[y : y + 128]
            * np.clip((value - 48) / 55, 0, 1)
            * np.clip((88 - np.ptp(rgb, axis=2)) / 40, 0, 1)
        )
        white = np.minimum(
            255, 176 + value[:, :, None] * 0.35 + np.array([-8, 0, 9], dtype="f")
        )
        tile[:] = np.rint(rgb + (white - rgb) * amount[:, :, None])
    result = BytesIO()
    Image.fromarray(pixels).save(result, format="PNG", compress_level=2)
    return result.getvalue()


def prepare(bank, source_path, target_path):
    """Replace only the embedded albedo, retaining all original clip bytes."""
    source, target = Path(source_path), Path(target_path)
    if source.resolve() == target.resolve():
        raise ValueError("Use a separate output GLB")
    target.parent.mkdir(parents=True, exist_ok=True)
    if bank != "MarianneWedding":
        return copyfile(source, target)
    actor, doc = subset(source, ())
    prim = doc["meshes"][0]["primitives"][0]
    material = doc["materials"][prim["material"]]
    tex = material["pbrMetallicRoughness"]["baseColorTexture"]["index"]
    image = doc["images"][doc["textures"][tex]["source"]]
    if (
        image["mimeType"] != "image/jpeg"
        or actor.pic.size != (4096, 4096)
        or not np.isclose(actor.v[:, 1].max(), 1.68)
    ):
        raise ValueError("Expected the uncorrected wedding mesh and albedo")
    view = doc["bufferViews"][image["bufferView"]]
    start = view["byteOffset"]
    end = start + view["byteLength"]
    png = gown(actor)
    shift = (len(png) - view["byteLength"] + 3) // 4 * 4
    binary = (
        actor.data[:start]
        + png
        + bytes(end + shift - start - len(png))
        + actor.data[end:]
    )
    for item in doc["bufferViews"]:
        if item.get("byteOffset", 0) >= end:
            item["byteOffset"] += shift
    view["byteLength"] = len(png)
    image["mimeType"] = "image/png"
    save(target, doc, binary)
    return target
