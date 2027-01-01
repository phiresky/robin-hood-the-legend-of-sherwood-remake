"""Leather, brass and steel surfaces for the campaign's rigid sword sets."""

import argparse
import io
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter
from scripts.third_person.actors import Model

from prop_normals import append, save
from reconstruct_sheath_mesh import scabbard, sword

WIDTH, HEIGHT = 1024, 512
# Color and roughness share UVs. Reserve gutters for minification.
CASE, BLADE, BAR, GRIP, POMMEL, BRASS, STEEL, PATINA, HIDE, LINING = range(10)
REGIONS = (
    (0, 0, 1024, 224),
    (0, 224, 1024, 324),
    (0, 324, 432, 440),
    (432, 324, 816, 512),
    (816, 324, 1024, 448),
    (0, 440, 108, 512),
    (108, 440, 216, 512),
    (216, 440, 324, 512),
    (324, 440, 432, 512),
    (816, 448, 1024, 512),
)
PAD = 7


def line(t, width):
    return np.exp(-np.square(t / width))


def pigment(base, value):
    return np.array(base) * value[..., None]


def paint(image, mask, tint):
    k = np.clip(mask, 0.0, 1.0)[..., None]
    return (1 - k) * image + k * tint


def texture_region(kind, w, h, seed):
    """Relief follows the modeled bevels and metal edges in local coordinates."""
    j, i = np.mgrid[:h, :w]
    u = ((i - PAD) / (w - 1 - 2 * PAD)).clip(0, 1)
    v = ((j - PAD) / (h - 1 - 2 * PAD)).clip(0, 1)

    # Correlated wear on two scales, with finer scratches along the metal.
    def noise(sigma):
        p = gaussian_filter(seed.normal(size=u.shape), sigma, mode="wrap")
        return p / p.std()

    fleck = noise(0.38)
    wear = noise(3.35)
    dapple = noise(13.0)
    brushed = noise((0.5, 8.5))
    tooth = 0.085 * fleck + 0.070 * wear + 0.105 * dapple
    steel = 0.042 * fleck + 0.032 * wear + 0.065 * dapple + 0.038 * brushed
    gold = 0.07 * fleck + 0.067 * wear + 0.087 * dapple
    dark = 1 - 0.33 * line(u, 0.028) - 0.27 * line(1 - u, 0.028)
    angular = np.cos(np.pi * 2 * v)
    edge = abs(angular)
    glint = 0.72 + 0.20 * np.cos(4 * np.pi * v) + 0.45 * line(edge - 0.70, 0.19)
    rough = np.full_like(u, 0.73)
    metallic = np.zeros_like(u)

    if kind == CASE:
        t = 24.012 * (1 - u)
        # Recessed stitching down both sides, with rubbed shoulders.
        leather = 1 + tooth - 0.20 * edge**4 + 0.15 * line(edge - 0.945, 0.037)
        seam = edge - 0.79
        stitch = line(seam, 0.035) * line(np.sin(t * 5.2), 0.73)
        leather += (
            0.22 * line(seam + 0.059, 0.021) - 0.53 * line(seam, 0.045) + 0.52 * stitch
        )
        leather += (
            0.11 * line(edge - 0.15, 0.27)
            - 0.22 * line(t - 2, 0.66)
            - 0.29 * line(t - 21.92, 0.88)
        )
        leather += (
            0.08 * line(np.sin(t * 8.4 + v * 1.3) + 0.8, 0.064) * line(t - 20, 2.1)
        )
        rgb = pigment((92, 52, 30), leather)
        # Thin embossed rules near each end of the leather.
        for center in (2.43, 2.65, 21.14, 21.36):
            rgb *= (
                1
                - 0.34 * line(t - center, 0.047)
                + 0.21 * line(t - center - 0.056, 0.036)
            )[..., None]
        tip = t >= 21.85
        band = t < 2.06
        metal = tip | band
        tone = glint + gold + 0.47 * line(edge - 0.92, 0.04)
        for rim in (0.02, 0.38, 0.96, 1.88, 2.05, 21.91, 22.16, 23.53):
            tone += 0.43 * line(t - rim, 0.043) - 0.32 * line(t - rim - 0.079, 0.058)
        rgb = paint(rgb, metal, pigment((168, 119, 63), tone))
        rough[metal] = 0.43
        metallic[metal] = 0.68
        # The darkened iron shoe sits between two brass rings.
        shoe = (t > 22.16) & (t < 23.51)
        rgb = paint(
            rgb,
            shoe,
            pigment((84, 80, 74), glint + steel + 0.42 * line(t - 23.35, 0.055)),
        )
        cuff = (t > 1.02) & (t < 1.83)
        rgb = paint(rgb, cuff, pigment((62, 33, 20), 1 + tooth - 0.15 * edge))
        rough[cuff] = 0.78
        metallic[cuff] = 0.05
    elif kind == BLADE:
        # Keep the cutting edge white and the groove darker than the bevel.
        t = abs(2 * v - 1)
        value = np.interp(
            t,
            [0, 0.15, 0.23, 0.33, 0.41, 0.62, 0.71, 0.90, 0.96, 1],
            [0.59, 0.63, 0.40, 0.73, 0.77, 0.89, 1.02, 1.12, 1.22, 1.08],
        )
        value += 0.15 * line(t - 0.35, 0.021) + 0.1 * line(t - 0.71, 0.023)
        value += 0.11 * np.sin(10 * u + v * 2) + steel
        rgb = pigment((201, 212, 223), value * (1 - 0.45 * line(u, 0.032)))
        rough[:] = 0.32 - 0.09 * t
        metallic[:] = 0.66
    elif kind == BAR:
        x = abs(2 * u - 1)
        y = 2 * v - 1
        brass = (x < 0.35) | (x > 0.85)
        light = 0.74 + 0.175 * np.sin(7.7 * x) + 0.16 * y + 0.27 * line(y - 0.6, 0.24)
        light += 0.37 * line(abs(y) - 0.88, 0.085) - 0.37 * line(abs(y) - 0.98, 0.051)
        for rim in (0.22, 0.35, 0.85, 0.96):
            light += 0.46 * line(x - rim, 0.013) - 0.35 * line(x - rim - 0.016, 0.011)
        light += 0.26 * line(abs(x - 0.09) + abs(y) * 0.13 - 0.079, 0.012)
        rgb = pigment((105, 103, 103), light + steel)
        rgb = paint(rgb, brass, pigment((174, 126, 69), light + gold))
        rough[:] = 0.38
        metallic[:] = 0.68
    elif kind == GRIP:
        cord = 0.5 + 0.5 * np.cos(2 * np.pi * (u * 11 + v))
        value = (
            0.88
            + 0.20 * cord
            - 0.36 * line(cord, 0.064)
            + 0.12 * line(cord - 0.68, 0.18)
            + tooth
            + 0.12 * line(edge - 0.82, 0.13)
        )
        rgb = pigment((85, 46, 26), value * dark)
    elif kind == POMMEL:
        brass = (u < 0.27) | (u > 0.85)
        value = (
            glint
            + 0.35 * line(u - 0.32, 0.042)
            + 0.45 * line(u - 0.83, 0.037)
            - 0.23 * line(u - 0.24, 0.038)
        )
        rgb = pigment((96, 93, 91), value + steel)
        rgb = paint(rgb, brass, pigment((181, 135, 80), value + gold))
        rough[:] = 0.39
        metallic[:] = 0.67
    elif kind == HIDE:
        s = abs(v - 0.5)
        rgb = pigment(
            (75, 40, 22),
            0.93 + tooth - 0.35 * line(s - 0.42, 0.019) + 0.27 * line(s - 0.47, 0.016),
        )
    elif kind == LINING:
        rgb = pigment((23, 13, 9), 1 + tooth)
    else:
        color = {BRASS: (177, 129, 69), STEEL: (104, 103, 103), PATINA: (111, 70, 36)}[
            kind
        ]
        rgb = pigment(
            color, 1 + gold + 0.31 * line(v - 0.38, 0.125) - 0.23 * line(v - 0.85, 0.09)
        )
        rough[:] = 0.42
        metallic[:] = 0.61
    pbr = np.stack(
        (np.ones_like(u), rough - 0.032 * wear - 0.053 * dapple, metallic), -1
    )
    return np.clip(np.round(rgb), 1, 255).astype("u1"), np.clip(
        np.round(pbr * 255), 0, 255
    ).astype("u1")


def textures():
    seed = np.random.default_rng(4137)
    rgb = np.zeros((HEIGHT, WIDTH, 3), "u1")
    pbr = np.empty_like(rgb)
    for kind, (x, y, r, b) in enumerate(REGIONS):
        rgb[y:b, x:r], pbr[y:b, x:r] = texture_region(kind, r - x, b - y, seed)
    return Image.fromarray(rgb), Image.fromarray(pbr).resize(
        (WIDTH // 2, HEIGHT // 2), Image.Resampling.BOX
    )


def place(uv, index, region, u, v):
    x, y, r, b = REGIONS[region]
    uv[index, 0] = (
        x + PAD + 0.5 + (r - x - 2 * PAD - 1) * np.clip(u, 0.0, 1.0)
    ) / WIDTH
    uv[index, 1] = (
        y + PAD + 0.5 + (b - y - 2 * PAD - 1) * np.clip(v, 0.0, 1.0)
    ) / HEIGHT


def cylinder(uv, xyz, normal, start, end, region, lo, hi, aspect=1.0):
    """Split the angular seam on duplicate quad corners. Keep the end caps flat."""
    rows = slice(start, end)
    x, y, z = xyz[rows].T
    angle = (np.arctan2(z * aspect, x) / (2 * np.pi)) % 1.0
    angle[np.isclose(angle, 1)] = 0
    phase = angle.reshape(-1, 4)
    wrap = np.ptp(phase, axis=1) > 0.5
    phase[wrap] = np.where(phase[wrap] < 0.5, phase[wrap] + 1, phase[wrap])
    place(uv, rows, region, (y - lo) / (hi - lo), angle)
    # Keep the steel junctions and the broad bevels crisp.
    side = normal[rows]
    direction = np.c_[x, y * 0, z * aspect**2]
    direction /= np.linalg.norm(direction, axis=1, keepdims=True)
    mask = (direction * side).sum(1) > 0.7
    side[mask] += 0.78 * (
        direction[mask] * np.linalg.norm(side[mask][:, [0, 2]], axis=1, keepdims=True)
        + side[mask] * [-1, 0, -1]
    )
    side /= np.linalg.norm(side, axis=1, keepdims=True)


def leather_tab(uv, points, start, sides, along):
    """Unroll the folded band. The two flat ends use separate planar UVs."""
    end = len(points) - 2 * sides
    cross = [k + d for k in range(sides) for d in (0, 0, 1, 1)]
    width = np.tile(np.array(cross) / sides, 5)
    span = points[start:end, along]
    place(uv, slice(start, end), HIDE, (span - span.min()) / np.ptp(span), width)
    for cap in (end, end + sides):
        area = slice(cap, cap + sides)
        p = np.delete(points[area], along, axis=1)
        a, b = ((p - p.min(0)) / np.ptp(p, axis=0)).T
        place(uv, area, HIDE, a, b)


def unwrap(name, points, normals, colors):
    """Map the known loft, cord and blade sections and reject changed topology."""
    uv = np.full((len(points), 2), np.nan)
    normal = normals.astype(float).copy()
    if name == "Scabbard hanger":
        if len(points) != 176:
            raise ValueError("Unexpected scabbard hanger")
        leather_tab(uv, points, 0, 8, 1)
        return uv.astype("<f4"), normal.astype("<f4")
    great = len(points) == 1738
    if name == "Scabbard":
        full_depth = len(points) in (1064, 1328)
        template = scabbard(1, full_depth=full_depth)
        scale = points[:, 1].min() / -0.414
    elif name == "Sword":
        template = sword(1, great)
        scale = points[:, 1].max() / (0.614 if great else 0.46)
    else:
        raise ValueError(f"No sword finish for {name}")
    xyz = points.astype(float) / scale
    n = len(template[0])
    if len(points) < n or not np.allclose(xyz[:n], template[0], atol=0.00002):
        raise ValueError(f"Unknown {name} layout")
    x, y, z = xyz.T
    # Planar mapping on the small fittings, caps and rivets.
    for ref, kind in [
        (0.53, BRASS),
        (0.14, STEEL),
        (0.24, PATINA),
        (0.01, LINING),
        (0.088, HIDE),
        (0.047, HIDE),
        (0.043, HIDE),
        (0.136, HIDE),
        (0.056, HIDE),
    ]:
        ids = np.flatnonzero(abs(colors[:, 0] - ref) < 0.0003)
        place(
            uv,
            ids,
            kind,
            0.5 + 16 * x[ids] + 8 * z[ids],
            0.5 + 0.44 * np.sin(75 * y[ids]) + 4 * z[ids],
        )
    if name == "Scabbard":
        if len(points) not in (n, n + 264):
            raise ValueError("Unexpected belt attachment")
        cylinder(uv, xyz, normal, 0, 11 * 48, CASE, -0.414, 0, 1.73)
        place(
            uv,
            slice(11 * 48, 12 * 48),
            BRASS,
            0.5 + x[528:576] * 21,
            0.5 + z[528:576] * 36,
        )
        last, lo, hi = (15, -0.399, -0.0045) if full_depth else (13, -0.037, 0)
        cylinder(uv, xyz, normal, 12 * 48, last * 48, LINING, lo, hi, 2.125)
        if len(points) > n:
            leather_tab(uv, xyz, n, 12, 2)
    else:
        reach, width, length, radius = (
            (0.094, 0.074, 0.52, 0.0225) if great else (0.060, 0.0565, 0.4, 0.0145)
        )
        cylinder(
            uv, xyz, normal, 0, 3 * 48, POMMEL, -reach - 0.017, -reach + 0.009, 1.13
        )
        cylinder(uv, xyz, normal, 4 * 48, 5 * 48, GRIP, -reach + 0.014, reach - 0.01)
        # Eight-sided windings with top and bottom caps.
        guard = n - 154 - 152
        for first in range(312, guard, 80):
            cylinder(
                uv, xyz, normal, first, first + 64, GRIP, -reach + 0.014, reach - 0.01
            )
        sl = slice(guard, guard + 152)
        t = x[sl] / width
        v = (y[sl] - reach - 0.007 * t * t) / 0.008
        v = np.where(abs(normal[sl, 1]) > 0.72, z[sl] / 0.011, v)
        place(uv, sl, BAR, 0.5 + 0.5 * t, 0.5 + 0.5 * v)
        ends = slice(guard + 144, guard + 152)
        place(
            uv, ends, PATINA, 0.5 + 65 * z[ends], 0.5 + 75 * (y[ends] - reach - 0.007)
        )
        sl = slice(guard + 152, n)
        u = (y[sl] - reach) / length
        width = np.interp(u, [0, 0.71, 0.90, 1], [1, 0.83, 0.59, 0.03])
        place(uv, sl, BLADE, u, 0.5 + 0.5 * x[sl] / (radius * width))
    if not np.isfinite(uv).all():
        raise ValueError(f"Missing material regions on {name}")
    return uv.astype("<f4"), normal.astype("<f4")


def add_texture(doc, binary, picture, name):
    stream = io.BytesIO()
    picture.save(stream, format="PNG")
    data = stream.getvalue()
    binary.extend(b"\0" * (-len(binary) % 4))
    view = len(doc["bufferViews"])
    doc["bufferViews"].append(
        {"buffer": 0, "byteOffset": len(binary), "byteLength": len(data)}
    )
    binary.extend(data)
    image = len(doc["images"])
    doc["images"].append({"bufferView": view, "mimeType": "image/png", "name": name})
    doc["textures"].append({"source": image})
    return {"index": len(doc["textures"]) - 1}


def build(src, dst, pair=None):
    if dst.resolve() == src.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the rigged source intact")
    m = Model(src)
    doc = m.doc
    binary = bytearray(m.data)
    if pair is None:
        pair = textures()
    color = add_texture(doc, binary, pair[0], "Sword fittings and leather")
    pbr = add_texture(doc, binary, pair[1], "Sword roughness and metal")
    painted = set()
    for i in m.props:
        node = m.nodes[i]
        name = node["name"]
        if name not in ("Sword", "Scabbard", "Scabbard hanger"):
            continue
        (part,) = doc["meshes"][node["mesh"]]["primitives"]
        attrs = part["attributes"]
        if name in painted or "TEXCOORD_0" in attrs or "COLOR_0" not in attrs:
            raise ValueError(f"Expected a single vertex-colored {name}")
        mat = doc["materials"][part["material"]]
        if (
            sum(
                pr["material"] == part["material"]
                for mesh in doc["meshes"]
                for pr in mesh["primitives"]
            )
            != 1
        ):
            raise ValueError(f"Shared material on {name}")
        uv, normals = unwrap(
            name,
            m.get(attrs["POSITION"]),
            m.get(attrs["NORMAL"]),
            m.get(attrs["COLOR_0"]),
        )
        idx = append(doc, binary, attrs["POSITION"], uv)
        doc["accessors"][idx]["type"] = "VEC2"
        attrs["TEXCOORD_0"] = idx
        attrs["NORMAL"] = append(doc, binary, attrs["NORMAL"], normals)
        del attrs["COLOR_0"]
        mat["pbrMetallicRoughness"] = {
            "baseColorTexture": color,
            "metallicRoughnessTexture": pbr,
            "metallicFactor": 1.0,
            "roughnessFactor": 1.0,
        }
        painted.add(name)
    if "Sword" not in painted:
        raise ValueError("No matching sword")
    save(m, binary, dst)
    return sorted(painted)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    print(build(**vars(parser.parse_args())))
