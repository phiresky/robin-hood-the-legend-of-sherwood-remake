"""Restore the two plain tabards and the metal finishes of Soldier A."""

import argparse
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage as nd
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scripts.third_person.actors import Model, material_index, variant_names

from merge_poses import write_glb
from reconstruct_color import _projector
from restore_body import base_color, body, compile_views


def ramp(x, start, end):
    return np.clip((x - start) / (end - start), 0, 1)


def mix(old, new, weight):
    return old + (new - old) * weight[:, None]


def greaves(tri, heights):
    """Cloth and metal overlap at the upper leg but occupy separate UV charts."""
    i = tri.ravel()
    j = np.roll(tri, 1, axis=1).ravel()
    graph = coo_matrix((np.ones(len(i)), (i, j)), shape=(len(heights),) * 2)
    count, group = connected_components(graph, directed=False)
    low = np.full(count, np.inf)
    np.minimum.at(low, group, heights)
    return low[group[tri[:, 0]]] < 20.25


def atlas(model, side=1536):
    """Project the bind pose onto the UV islands and pad their edges."""
    p = body(model)
    attr = p["attributes"]
    v = model.get(attr["POSITION"])
    if v.shape != (34027, 3) or not np.isclose(np.ptp(v[:, 1]), 1.8):
        raise ValueError("Expected the restored Soldier A body")
    xyz = np.ascontiguousarray(v * 58 / 1.8, "f")
    uv = np.ascontiguousarray(model.get(attr["TEXCOORD_0"]), "f")
    tri = np.ascontiguousarray(model.get(p["indices"]).reshape(-1, 3), "i")
    if len(uv) != len(v) or tri.min() < 0 or tri.max() >= len(v):
        raise ValueError("Invalid Soldier A body UVs or triangles")

    def project(faces):
        field = np.zeros((side, side, 4), "f")
        _projector().transfer_uv(
            len(faces),
            faces.ctypes.data,
            uv.ctypes.data,
            xyz.ctypes.data,
            side,
            side,
            field.ctypes.data,
        )
        return field

    metal = project(tri[greaves(tri, xyz[:, 1])])[:, :, 3] > 0
    field = project(tri)
    points = field[:, :, :3] / np.maximum(1, field[:, :, 3:])
    distance, ij = nd.distance_transform_edt(field[:, :, 3] == 0, return_indices=True)
    near = (distance > 0) & (distance <= 10)
    points[near] = points[tuple(ij[:, near])]
    metal[near] = metal[tuple(ij[:, near])]
    return points, metal


def zones(xyz, metal, size):
    """Chest, lining, and plate. Leave the hands and the leather belt bare."""
    x, y, z = xyz.transpose(2, 0, 1)
    u = abs(x)
    chest = ramp(y, 37.7, 38.85) * ramp(y, 43.8, 42.7) * ramp(u, 6.45, 5.55)
    hem = ramp(y, 20.55, 21.8) * ramp(y, 27.7, 26.6) * ramp(u, 9.12, 8.5) * ~metal
    helmet = ramp(y, 46.6, 49.4) * ramp(u, 5.1, 3.8)
    legs = np.maximum(metal, ramp(y, 23.5, 20.7))
    arms = (
        ramp(u, 5.7, 7.36)
        * ramp(u, 14.4, 12.4)
        * ramp(y, 30.15, 32.25)
        * ramp(y, 48.5, 46.1)
    )
    armor = np.maximum(helmet, np.maximum(legs * 0.63, arms * 0.73))
    armor *= (x != 0) | (y != 0) | (z != 0)
    mask = np.rint(np.stack([chest, hem, armor], axis=2) * 255).astype("u1")
    return np.asarray(Image.fromarray(mask).resize(size, Image.Resampling.BILINEAR))


def weave(xyz, red, target):
    """Match folds around the torso using dyed cloth adjoining the stripe."""
    x, y, z = xyz.transpose(2, 0, 1)
    h, w = x.shape
    chest = (abs(x) < 6.48) & (abs(y - 40.8) < 5) & (abs(z) < 6)
    scarlet = np.asarray(red.resize((w, h)))[chest].astype("f")
    painted = np.asarray(target.resize((w, h)))[chest].astype("f")
    r, g, b = scarlet.T
    dye = (r > 55) & (g < r * 0.19) & (b < r * 0.23)
    n = 160
    angle = np.floor(np.arctan2(x[chest], z[chest]) * n / (2 * np.pi)).astype(int) % n
    y = y[chest]

    def average(mask, colors, radius):
        def spread(values):
            counts = np.bincount(angle[mask], values, minlength=n)
            return nd.gaussian_filter1d(counts, radius, mode="wrap")

        weights = spread(np.ones(mask.sum()))
        if not weights.any():
            raise ValueError("No matching cloth in the red uniform")
        sums = np.stack([spread(channel) for channel in colors[mask].T], axis=1)
        return (sums / weights.clip(min=0.01)[:, None])[angle]

    low = average(dye & (y > 38.1) & (y < 39.23), painted, 2.3)
    high = average(dye & (y > 42.4) & (y < 43.58), painted, 2.3)
    tint = mix(low, high, ramp(y, 38.85, 42.71))
    # Preserve the fabric grain relative to the brightness of the white band.
    brightness = (0.7 * r + 0.3 * g)[:, None]
    exposure = average((g > r * 0.5) & (r > 125), brightness, 3)
    field = np.zeros((*chest.shape, 4), "u1")
    field[chest] = np.rint(np.column_stack([tint, exposure])).clip(1, 255)
    return np.asarray(
        Image.fromarray(field).resize(red.size, Image.Resampling.BILINEAR)
    )


def brass(v):
    luminance = v @ np.array([0.30, 0.59, 0.11], "f")
    value = np.interp(
        luminance, [0, 20, 45, 95, 160, 230, 255], [0, 31, 76, 151, 207, 247, 255]
    )
    gold = value[:, None] * np.array([1.13, 0.888, 0.51])
    light = np.minimum(luminance * 1.04 + 4, 255)
    return mix(gold, light[:, None], 0.85 * ramp(luminance, 120, 240))


def finish(old, red, mask, field, slot):
    v = old.astype("f")
    r, g, _ = red.astype("f").T
    chest, hem, plate = mask.astype("f").T / 255
    ratio = g / np.maximum(r, 1)
    if slot == 4:
        lining = [44, 36, 32]
    elif slot == 5:
        lining = [34, 44, 86]
        # Exclude the bright cloth, warm leather and exposed fingers.
        metal = (1 - ramp(v[:, 1] - v[:, 2], 55, 96)) * (
            1 - ramp(v[:, 0] - v[:, 1], 30, 54)
        )
        v = mix(v, brass(v), plate * metal * 0.88)
    else:
        raise ValueError("Only 04 and 05 wear plain tabards")
    hem *= ramp(ratio, 0.08, 0.72) * ramp(r, 39, 103)
    v = mix(v, (r / 205)[:, None] * np.array(lining, "f"), hem)
    torso = chest > 0
    f = field[torso].astype("f")
    strength = ramp(f[:, 3], 50, 120) * chest[torso]
    shade = (0.7 * r[torso] + 0.3 * g[torso]) / np.maximum(f[:, 3], 1.0)
    grain = ramp(ratio[torso], 0.48, 0.78) * (shade.clip(0.90, 1.10) - 1)
    dyed = f[:, :3] * (1 + 0.59 * grain[:, None])
    v[torso] = mix(v[torso], dyed, strength)
    return np.rint(v).clip(0, 255).astype("u1")


def tabard(xyz, masks, old, red, slot):
    if old.size != red.size or masks.shape[:2] != old.size[::-1]:
        raise ValueError("Soldier A uniform atlases must share a resolution")
    field = weave(xyz, red, old)
    result = np.array(old)
    for arr, ref, zones, dye in zip(
        *[
            np.array_split(layer, 16)
            for layer in (result, np.asarray(red), masks, field)
        ],
        strict=True,
    ):
        use = zones.any(-1)
        arr[use] = finish(arr[use], ref[use], zones[use], dye[use], slot)
    return Image.fromarray(result)


def lion(black, scarlet):
    """Subdue the silver lion on black, keeping the rim, wear and reverse."""
    if black.size != scarlet.size:
        raise ValueError("Shield atlases must share a resolution")
    result = np.array(black)
    for dst, ref in zip(
        np.array_split(result, 8), np.array_split(np.asarray(scarlet), 8), strict=True
    ):
        r, g, b = ref.astype("f").transpose(2, 0, 1)
        paint = ramp(r - np.maximum(g, b), 23, 87)
        target = dst * np.array([0.56, 0.54, 0.49], "f")
        dst[:] = np.rint(dst + (target - dst) * paint[:, :, None]).clip(0, 255)
    return Image.fromarray(result)


def slots(model):
    names = variant_names(model.doc, "Soldier A")
    if names != [f"Soldier A{i:02}" for i in range(6)]:
        raise ValueError("Expected all six Soldier A uniforms in order")
    (shield,) = [n for n in model.nodes if n.get("name") == "Shield"]
    board = model.doc["meshes"][shield["mesh"]]["primitives"][0]
    views = {}
    for part, primitive in (("coat", body(model)), ("shield", board)):
        for i in range(len(names)):
            idx = material_index(model.doc, primitive, i)
            views[part, i] = base_color(model, idx)
    if len({im["bufferView"] for im in views.values()}) != len(views):
        raise ValueError("Soldier A uniforms need independent base colors")
    return views


def build(src, dst):
    if dst.resolve() == src.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the original uniforms intact")
    model = Model(src)
    images = slots(model)
    edits = {}

    def read(part, slot):
        view = images[part, slot]["bufferView"]
        with Image.open(BytesIO(model.view(view))) as pic:
            return pic.convert("RGB")

    def write(part, slot, pic):
        image = images[part, slot]
        stream = BytesIO()
        if image["mimeType"] == "image/jpeg":
            pic.save(stream, "JPEG", quality=97, subsampling=0)
        elif image["mimeType"] == "image/png":
            pic.save(stream, "PNG", compress_level=3)
        else:
            raise ValueError("Unsupported base color map")
        edits[image["bufferView"]] = stream.getvalue()

    xyz, metal = atlas(model)
    red = read("coat", 3)
    masks = zones(xyz, metal, red.size)
    for i in (4, 5):
        old = read("coat", i)
        stripe = np.asarray(old)[masks[:, :, 0] > 240]
        if len(stripe) == 0 or np.median(stripe[:, 2]) < 84:
            raise ValueError("Expected striped source uniforms")
        write("coat", i, tabard(xyz, masks, old, red, i))
    write("shield", 4, lion(read("shield", 4), read("shield", 3)))
    blob = compile_views(model, edits)
    dst.parent.mkdir(parents=True, exist_ok=True)
    write_glb(dst, model.doc, blob)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
