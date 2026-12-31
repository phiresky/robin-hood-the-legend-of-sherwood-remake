"""Finish the articulated crossbow with a fitted wood, leather and metal atlas.

The fitted limb, stirrup, shaft, stock, string and bolt surfaces keep their
exact triangle positions. Only the colors, UVs and hard edges change.
"""

import argparse
import io
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage
from scripts.third_person.actors import Model

from prop_normals import append, apply_split, rigid, save
from stock_restore_rig import bevel, stock_shapes

WIDTH = 512
HEIGHT = 256
# Leave four texels of padding on every strip. V runs from the top of
# a part to its underside. The bow and stirrup mirror front and back.
SIDE, FLAT, LIMB, STIRRUP, RAIL, CAP, CLAMP = range(7)
STRIPS = ((0, 48), (48, 96), (96, 144), (144, 176), (176, 192), (192, 224), (224, 256))


def spot(t, width):
    return np.exp(-np.square(t / width))


def color(base, brightness):
    return np.array(base) * brightness[..., None]


def plate(image, mask, paint):
    alpha = np.clip(mask, 0, 1)[..., None]
    return (1.0 - alpha) * image + alpha * paint


def rivet(image, u, v, x, y, radius):
    a, b = (u - x) / radius, (v - y) / radius
    r = np.hypot(a, b)
    outer = (1.30 - r) * 5
    inner = (1.0 - r) * 5
    relief = (
        1.0
        - 0.19 * a
        - 0.35 * b
        - 0.28 * r * r
        + 0.55 * spot(np.hypot(a + 0.18, b + 0.28), 0.25)
    )
    return plate(
        plate(image, outer, [48, 34, 24]), inner, color([201, 163, 105], relief)
    )


def grain(rng, u, v, tint, frequency):
    size = u.shape
    long = ndimage.gaussian_filter(rng.normal(size=size), (0.78, 13.0))
    slow = ndimage.gaussian_filter(rng.normal(size=size), (2.0, 19.0))
    warp = (
        0.06 * np.sin(11 * u + v * 1.6) + 0.025 * np.sin(32 * u - 3.1 * v) + 0.56 * slow
    )
    vein = np.sin(frequency * (v + warp))
    val = (
        1.0 + 0.78 * long + 0.40 * slow + 0.039 * vein - 0.10 * spot(vein + 0.97, 0.16)
    )
    return color(tint, val + 0.027 * rng.normal(size=size))


def strip(kind, h, rng):
    v, u = np.mgrid[:h, :WIDTH]
    u = (u - 4) / (WIDTH - 9)
    v = 2 * (v - 4) / (h - 9) - 1
    noise = rng.normal(size=u.shape)
    leather = np.array([91.0, 52.0, 30.0])
    brass = np.array([184.0, 139.0, 74.0])
    if kind in (SIDE, FLAT):
        z = u * 23.38 - 7.98
        image = grain(rng, u, v, [138, 99, 59], 26.0)
        score = abs(v) - 0.57
        # A shallow double incised line along the beveled edges.
        image *= (
            1.0
            - 0.41 * spot(score, 0.047)
            + 0.215 * spot(score - 0.063, 0.047)
            + 0.09 * spot(score - 0.28, 0.12)
        )[..., None]
        for x in (-6.6, 13.61):
            image = plate(image, (0.137 - abs(z - x)) * 23.0, [59, 38, 21])
            image = plate(image, (0.075 - abs(z - x)) * 18.0, brass)
        if kind == SIDE:
            for x in (-5.61, -2.68, 10.94):
                image = rivet(image, z, v * 0.925, x, 0.0, 0.163)
            # Narrow fitted iron plates around the lock and the bow seat.
            for x, width in ((-4.15, 1.05), (12.48, 0.81)):
                r = np.abs(z - x) + 0.42 * np.abs(v)
                metal = color(
                    [119, 115, 98],
                    1.0
                    - 0.24 * v
                    + 0.055 * noise
                    + 0.23 * spot(r - width + 0.15, 0.041),
                )
                image = plate(image, (width + 0.093 - r) * 16.0, [50, 34, 19])
                image = plate(image, (width - r) * 16.0, metal)
                for dx in (-0.41, 0.41):
                    image = rivet(image, z, v * 0.925, x + dx, 0.0, 0.126)
        else:
            image *= (1.0 - 0.16 * spot(v, 0.27))[..., None]
        return image
    if kind == LIMB:
        image = grain(rng, u, v, [151, 103, 54], 20.0)
        s = np.abs(u - 0.5) * 2.0
        image *= (1.0 - 0.12 * v + 0.14 * spot(v + 0.42, 0.23))[..., None]
        # Leather bindings near the latch and both nocks.
        for center, width in ((0.126, 0.055), (0.914, 0.044)):
            z = np.abs(s - center)
            wrap = np.cos((s * 46 + v * 0.39) * 2.0 * np.pi)
            image = plate(image, (width + 0.008 - z) * 340.0, [53, 30, 18])
            image = plate(
                image,
                (width - z) * 340.0,
                color(leather, 1.1 - 0.13 * v + 0.126 * wrap + 0.048 * noise),
            )
            image = plate(image, (0.006 - abs(width - z - 0.006)) * 235.0, brass)
        return image
    if kind == STIRRUP:
        light = 1.0 - 0.167 * v + 0.062 * noise + 0.19 * spot(v + 0.52, 0.16)
        light += 0.10 * np.sin(u * 48 + v) + 0.06 * np.cos(u * 33 - v * 2.0)
        return color([142, 141, 132], light)
    if kind == RAIL:
        return color([177, 159, 122], 1.0 - 0.26 * v + 0.04 * noise)
    if kind == CAP:
        return color(
            leather,
            1.13
            + 0.075 * noise
            - 0.26 * v
            + 0.16 * spot(v + 0.7, 0.15)
            - 0.31 * spot(u - 0.8, 0.03),
        )
    if kind != CLAMP:
        raise ValueError(f"Unknown crossbow strip {kind}")
    metal = color(
        [127.0, 126.0, 115.0],
        1.0
        - 0.21 * v
        + 0.046 * noise
        + 0.18 * spot(v + 0.56, 0.12)
        - 0.23 * spot(v - 0.73, 0.07),
    )
    for x in (0.12, 0.88):
        metal = plate(metal, (0.044 - abs(u - x)) * 145.0, brass)
    return rivet(metal, u * 1.64, v, 0.82, 0.0, 0.19)


def texture():
    rng = np.random.default_rng(116)
    # One color balance per material across all poses and uniforms.
    # The wooden stock catches more light than the bent limbs and rails.
    balance = (
        (1.23, 1.27, 1.22),
        (0.96, 1.00, 1.05),
        (0.77, 0.84, 0.88),
        (0.74, 0.76, 0.87),
        (0.70, 0.65, 0.70),
        (1.23, 1.27, 1.22),
        (0.74, 0.76, 0.87),
    )
    strips = [strip(i, hi - lo, rng) * balance[i] for i, (lo, hi) in enumerate(STRIPS)]
    return Image.fromarray(np.clip(np.rint(np.vstack(strips)), 0, 255).astype("u1"))


def unwrap(points, normal):
    """Match the fitted ring and bevel order, with distances in game pixels."""
    if points.shape != (702, 3) or normal.shape != points.shape:
        raise ValueError("Expected the restored crossbow before its rim pass")
    px = 15.4 / points[470, 2]
    v = points.astype(float) * px
    uv = np.full((len(v), 2), np.nan)

    def map_strip(ids, key, u, t):
        lo, hi = STRIPS[key]
        uv[ids, 0] = (4.5 + np.clip(u, 0.0, 1.0) * (WIDTH - 9)) / WIDTH
        uv[ids, 1] = (
            lo + 4.5 + np.clip((1.0 - t) * 0.5, 0.0, 1.0) * (hi - lo - 9)
        ) / HEIGHT

    sections = 21
    count = sections * 22
    # Each bow segment starts and ends at the center of a ten-sided cap.
    bars = v[:count].reshape(sections, 22, 3)
    for i, bar in enumerate(bars):
        start, end = bar[[0, 3]]
        if i not in (0, 18) and np.linalg.norm(start - bars[i - 1, 3]) > 1.0e-4:
            raise ValueError("Discontinuous crossbow ring sequence")
        radius = np.linalg.norm(bar[1] - start)
        ids = np.arange(i * 22, i * 22 + 22)
        if i < 18:
            u = 0.5 + 0.5 * bar[:, 0] / bars[17, 3, 0]
            key = LIMB
        else:
            # Follow the bend rather than flattening the two parallel arms.
            delta = end - start
            u = (i - 18 + (bar - start) @ delta / (delta @ delta)) / 3.0
            key = STIRRUP
        map_strip(ids, key, u, bar[:, 1] / radius)

    for shape, key in zip(stock_shapes(), (SIDE, CAP, RAIL, RAIL, CLAMP), strict=True):
        expected, _, _ = bevel(*shape)
        ids = np.arange(count, count + len(expected))
        count += len(ids)
        if not np.allclose(v[ids], expected, atol=2.0e-5):
            raise ValueError("Unexpected crossbow stock layout")
        x, y, w, h, _, z0, z1 = shape
        u = (v[ids, 2] - z0) / (z1 - z0)
        across = (v[ids, 0] - x) / w
        vertical = (v[ids, 1] - y) / h
        face = abs(normal[ids, 1]) > 0.85
        t = np.where(face, across, vertical)
        cap = abs(normal[ids, 2]) > 0.9
        u[cap] = 0.5 + 0.48 * across[cap]
        map_strip(ids, key, u, t)
        if key == SIDE:
            map_strip(ids[face | cap], FLAT, u[face | cap], t[face | cap])
    if count != len(v) or not np.isfinite(uv).all():
        raise ValueError("Incomplete crossbow atlas")
    return uv.astype("<f4")


def finish_material(doc, binary, part, uv):
    dst = io.BytesIO()
    texture().save(dst, format="PNG")
    png = dst.getvalue()
    binary.extend(b"\0" * (-len(binary) % 4))
    view = len(doc["bufferViews"])
    doc["bufferViews"].append(
        {"buffer": 0, "byteOffset": len(binary), "byteLength": len(png)}
    )
    binary.extend(png)
    source = len(doc["images"])
    doc["images"].append(
        {"bufferView": view, "mimeType": "image/png", "name": "Stock and limbs"}
    )
    tex = len(doc["textures"])
    doc["textures"].append({"source": source})
    # The moving strings and bolt share the original material.
    mat = doc["materials"][part["material"]]
    pbr = dict(mat["pbrMetallicRoughness"], baseColorTexture={"index": tex})
    doc["materials"].append(
        dict(mat, name="Crossbow stock and limbs", pbrMetallicRoughness=pbr)
    )
    part["material"] = len(doc["materials"]) - 1
    attrs = part["attributes"]
    src = attrs["POSITION"]
    idx = append(doc, binary, src, uv)
    doc["accessors"][idx]["type"] = "VEC2"
    attrs["TEXCOORD_0"] = idx
    del attrs["COLOR_0"]


def build(src, dst):
    if src.resolve() == dst.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the input rig intact")
    m = Model(src)
    doc = m.doc
    binary = bytearray(m.data)
    updated = {}
    for name, part, result in rigid(m):
        ids, _, _, count = result
        attrs = part["attributes"]
        if name == "Crossbow":
            if count != 21 or "Crossbow" in updated:
                raise ValueError(
                    "Expected eighteen limb sections and three stirrup sections"
                )
            uv = unwrap(m.get(attrs["POSITION"]), m.get(attrs["NORMAL"]))
        apply_split(m, binary, name, part, result)
        if name == "Crossbow":
            finish_material(doc, binary, part, uv[ids])
        updated[name] = count
    if "Crossbow" not in updated:
        raise ValueError("Expected a fitted crossbow before the hard rim pass")
    save(m, binary, dst)
    return updated


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    print(build(**vars(parser.parse_args())))
