"""Refine Will's silhouette and restore two civilian dress palettes."""

from io import BytesIO
from pathlib import Path
from shutil import copyfile

import numpy as np
from carryfit import subset
from PIL import Image, ImageDraw, ImageFilter
from repair_cast import save

BANKS = ("WillScarlet", "WomanCivilianFriend", "WomanCivilianPoor")


def _smooth(t):
    s = np.clip(t, 0, 1)
    return s * s * (3 - 2 * s)


def _shape(points):
    """Add volume in bind space. Keep grips fixed and taper depth at the shield."""
    x, y, z = points.T
    reach = np.abs(x)
    sleeve = _smooth((y - 1.02) / 0.20)
    body = _smooth((y - 0.62) / 0.32) * _smooth((0.36 + 0.15 * sleeve - reach) / 0.21)
    head = _smooth((y - 1.48) / 0.12)
    dx = body * (0.16 - 0.04 * head) * x
    dz = body * (0.29 - 0.17 * head) * z * _smooth((z + 0.15) / 0.115)
    # Broaden the boots around each calf without changing stance or foot height.
    boots = _smooth((0.75 - y) / 0.23) * _smooth((reach - 0.035) / 0.06)
    dx += 0.09 * boots * (x - np.sign(x) * (0.225 - 0.079 * y))
    dz += 0.105 * boots * (z + 0.04)
    return points + np.column_stack((dx, np.zeros_like(y), dz))


def _unit(a):
    return a / np.linalg.norm(a, axis=1, keepdims=True).clip(min=1e-10)


def _tailor(actor, doc, attributes):
    v = actor.v.astype(float)
    n = actor.get(attributes["NORMAL"]).astype(float)
    t = actor.get(attributes["TANGENT"]).astype(float)
    # Transform the shading basis with the local derivative of the cloth fit.
    step = 1e-5
    jac = np.stack(
        [(_shape(v + d) - _shape(v - d)) / (2 * step) for d in np.eye(3) * step], axis=2
    )
    if np.min(np.linalg.det(jac)) <= 0:
        raise ValueError("Non-invertible body transform")
    normals = _unit(np.linalg.solve(jac.transpose(0, 2, 1), n[:, :, None])[:, :, 0])
    t[:, :3] = _unit(np.einsum("nij,nj->ni", jac, t[:, :3]))
    blob = bytearray(actor.data)
    for name, array in [("POSITION", _shape(v)), ("NORMAL", normals), ("TANGENT", t)]:
        item = doc["accessors"][attributes[name]]
        view = doc["bufferViews"][item["bufferView"]]
        data = array.astype("<f4")
        if (
            view.get("byteStride")
            or item["componentType"] != 5126
            or data.nbytes != view["byteLength"]
        ):
            raise ValueError("Expected tightly packed body mesh")
        off = view.get("byteOffset", 0) + item.get("byteOffset", 0)
        blob[off : off + data.nbytes] = data.tobytes()
        if "min" in item:
            item["min"] = data.min(0).tolist()
            item["max"] = data.max(0).tolist()
    return blob


def _skirt(actor, blue):
    """Feather the cloth correction away from hands, head and soles."""
    y = actor.v[:, 1]
    # Keep skin islands entirely out of the cloth mask. Some skirt folds
    # run directly behind the crossed wrists in the reference pose.
    joint = actor.j[np.arange(len(y)), np.argmax(actor.w, axis=1)]
    hands = [i for i, n in enumerate(actor.ids) if actor.nodes[n].name.endswith("Hand")]
    protected = (y > 1.32) | np.isin(joint, hands) | (y < 0.025)
    mask = Image.new("L", actor.pic.size)
    draw = ImageDraw.Draw(mask)
    uv = (actor.uv * np.array(mask.size)).astype(int)[actor.faces]
    forbidden = protected[actor.faces].any(1)
    for skip in (False, True):
        for points in uv[forbidden == skip].reshape(-1, 6).tolist():
            draw.polygon(points, fill=0 if skip else 255)
            draw.line(points + points[:2], fill=0 if skip else 255, width=20)
    strength = np.minimum(
        np.asarray(mask), np.asarray(mask.filter(ImageFilter.GaussianBlur(radius=10)))
    )
    pixels = np.array(actor.pic)
    for start in range(0, len(pixels), 128):
        tile = pixels[start : start + 128]
        rgb = tile.astype("f")
        r, g, b = rgb.transpose(2, 0, 1)
        if blue:
            color = _smooth((np.maximum(g, b) - r - 5) / 20) * _smooth(
                (b - r + 10) / 24
            )
            gain = (1.15, 1.43, 1.53)
            lift = (2, 16, 19)
        else:
            color = _smooth((g - b - 5) / 22) * _smooth((1.62 * g - r) / 20)
            gain = (1.21, 1.42, 1.50)
            lift = (9, 14, 6)
        opacity = color * strength[start : start + 128] / 255
        target = np.minimum(rgb * gain + lift, 255)
        tile[:] = np.rint(rgb + (target - rgb) * opacity[:, :, None])
    result = BytesIO()
    Image.fromarray(pixels).save(result, format="PNG", compress_level=4)
    return result.getvalue()


def _palette(actor, doc, primitive, blue):
    mat = doc["materials"][primitive["material"]]
    tex = mat["pbrMetallicRoughness"]["baseColorTexture"]["index"]
    image = doc["images"][doc["textures"][tex]["source"]]
    if image["mimeType"] != "image/jpeg":
        raise ValueError("Expected uncorrected civilian albedo")
    view = doc["bufferViews"][image["bufferView"]]
    start = view["byteOffset"]
    end = start + view["byteLength"]
    png = _skirt(actor, blue)
    pad = (view["byteLength"] - len(png)) % 4
    shift = len(png) + pad - view["byteLength"]
    for item in doc["bufferViews"]:
        if item.get("byteOffset", 0) >= end:
            item["byteOffset"] += shift
    view["byteLength"] = len(png)
    image["mimeType"] = "image/png"
    return actor.data[:start] + png + bytes(pad) + actor.data[end:]


def prepare(bank, model, candidate):
    """Run after motion edits. All affected banks require a full sprite rebake."""
    source, target = Path(model), Path(candidate)
    if source.resolve() == target.resolve():
        raise ValueError("Use a separate output GLB")
    target.parent.mkdir(parents=True, exist_ok=True)
    if bank not in BANKS:
        return copyfile(source, target)
    actor, doc = subset(source, ())
    prim = doc["meshes"][0]["primitives"][0]
    if bank == "WillScarlet":
        binary = _tailor(actor, doc, prim["attributes"])
    else:
        binary = _palette(actor, doc, prim, bank == "WomanCivilianFriend")
    save(target, doc, binary)
    return target
