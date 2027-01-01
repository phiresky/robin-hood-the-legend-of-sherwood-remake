"""Mount the leather handgrip on the back of the packed Soldier A shield."""

import argparse
from pathlib import Path

import numpy as np

from arsenal import box, iron, leather, placed, segment, steel, trimesh
from halberd_hands import prop_scale, subset
from hood_fit import prop_primitive
from repair_cast import save
from shield_fit import GRIP


def geometry(px, *, winding=1.0):
    x, y, z = GRIP

    def end(v):
        return [x, y + v, z]

    parts = [segment(end(-3.3), end(3.3), 0.52 * winding, leather)]
    for sign in (-1, 1):
        sy = y + 3.4 * sign
        parts.append(segment(end(2.85 * sign), end(3.6 * sign), 0.61, iron))
        parts.append(segment(end(2.82 * sign), end(3 * sign), 0.57, steel))
        parts.append(placed(box(1.05, 0.72, 3.8, iron), [x, sy, 0.06]))
        parts.append(placed(box(2.5, 1.34, 0.66, iron), [x, sy, 1.55]))
        for off in (-0.88, 0.88):
            parts.append(segment([x + off, sy, 1.08], [x + off, sy, 1.42], 0.19, steel))
    for p in np.linspace(-2.45, 2.45, 9):
        parts.append(
            segment(end(p), end(p + 0.07), 0.53 * winding, [0.058, 0.027, 0.012])
        )
    m = trimesh.util.concatenate([o for o, c in parts])
    rgb = np.vstack([np.tile(c, (len(o.vertices), 1)) for o, c in parts])
    return m.vertices / px, m.vertex_normals.copy(), rgb, m.faces


def add(src, dst):
    if src.stem not in ("Soldier A00", "Soldier A") or src.resolve() == dst.resolve():
        raise ValueError("Use a Soldier A bank and separate output")
    a, doc = subset(src, ("WaitingUpright",))
    px = prop_scale(a, "Soldier A00")
    mesh = doc["meshes"][a.nodes[a.names["Shield"]].mesh]
    if len(mesh["primitives"]) != 1:
        raise ValueError("Expected the bare one-piece shield")
    doc["materials"].append(
        {
            "name": "Leather shield grip",
            "pbrMetallicRoughness": {"metallicFactor": 0.17, "roughnessFactor": 0.62},
        }
    )
    data = bytearray(a.data)
    prim = prop_primitive(doc, data, geometry(px))
    mesh["primitives"].append(prim)
    save(dst, doc, data)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    args = p.parse_args()
    add(args.src, args.dst)
