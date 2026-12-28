"""Calibrate crossbow limb, rail and stirrup visibility in a numbered uniform."""

import argparse
from pathlib import Path

import numpy as np

from arsenal import ash, cord, leather, steel, wood
from carryfit import subset
from prod_fit import thicken
from repair_cast import save


def shape(vertices, colors):
    # The upper metal strip shares its color with the separate stirrup.
    expected = np.repeat(
        [wood, steel, leather, ash, cord, steel], [8, 8, 8, 396, 44, 66], axis=0
    )
    if colors.shape != expected.shape or not np.allclose(colors, expected):
        raise ValueError("Expected a calibrated stock with the original vertex colors")
    v = vertices.copy()
    rgb = colors.copy()
    limb = slice(24, 420)
    stirrup = slice(464, 530)
    v[limb] = thicken(v[limb], 0.8)
    v[stirrup] = thicken(v[stirrup], 1.75)
    # Convert measured display gains into linear vertex color multipliers.
    for region, gain in (
        (slice(0, 8), (0.89, 0.97, 1.0)),
        (slice(8, 16), (0.77, 0.62, 0.48)),
        (limb, (0.76, 0.68, 0.60)),
        (stirrup, (0.80, 0.78, 0.72)),
    ):
        rgb[region] *= np.power(gain, 2.2)
    return v, rgb


def finish(src, dest):
    if src.resolve() == dest.resolve():
        raise ValueError("Use a separate output")
    a, doc = subset(src, ("",))
    mesh = a.nodes[a.names["Crossbow"]].mesh
    (pr,) = a.a.meshes[mesh].primitives
    attrs = (pr.attributes.POSITION, pr.attributes.COLOR_0)
    binary = bytearray(a.data)
    for attr, values in zip(
        attrs, shape(*(a.get(attr) for attr in attrs)), strict=True
    ):
        acc = doc["accessors"][attr]
        view = doc["bufferViews"][acc["bufferView"]]
        offset = acc.get("byteOffset", 0)
        if (
            values.dtype != np.float32
            or view.get("byteStride", 12) != 12
            or offset + values.nbytes > view["byteLength"]
        ):
            raise ValueError("Expected contiguous float32 crossbow attributes")
        start = view.get("byteOffset", 0) + offset
        binary[start : start + values.nbytes] = values.tobytes()
        acc.update(min=values.min(0).tolist(), max=values.max(0).tolist())
    save(dest, doc, binary)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    finish(args.src, args.out / args.src.name)
