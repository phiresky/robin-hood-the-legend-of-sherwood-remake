"""Fit the short sword inside RobinTown's textured leather scabbard."""

import argparse
from pathlib import Path

import numpy as np
from scripts.third_person.actors import Model

from prop_normals import append, save
from reconstruct_sheath_mesh import scabbard, sword
from sprite_origin import add_origin
from sword_surface import unwrap

HEIGHT = 1.79
SEAT = 0.1181


def build(src, dst):
    if dst.resolve() == src.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the rigged source intact")
    model = Model(src)
    doc = model.doc
    ids = {n.get("name"): i for i, n in enumerate(model.nodes)}
    if "Town hood" not in ids or "RightGrasp" not in ids:
        raise ValueError("Expected the town disguise and articulated hands")

    def part(name, mesh):
        node = model.nodes[ids[name]]
        (pr,) = doc["meshes"][node["mesh"]]["primitives"]
        attrs = pr["attributes"]
        if set(attrs) != {"POSITION", "NORMAL", "TEXCOORD_0"}:
            raise ValueError("Expected textured " + name)
        if doc["accessors"][pr["indices"]]["componentType"] != 5123 or any(
            doc["accessors"][i]["componentType"] != 5126 for i in attrs.values()
        ):
            raise ValueError("Unexpected accessor format on " + name)
        expected, _, _, indices = mesh
        v = model.get(attrs["POSITION"])
        if (
            v.shape != expected.shape
            or not np.allclose(v, expected, atol=1e-6, rtol=0)
            or not np.array_equal(model.get(pr["indices"]).ravel(), indices)
        ):
            raise ValueError("Unexpected topology on " + name)
        return pr

    part("Sword", sword(HEIGHT, False))
    case = part("Scabbard", scabbard(HEIGHT))
    v, n, colors, f = scabbard(HEIGHT, full_depth=True)
    uv, normals = unwrap("Scabbard", v, n, colors)
    binary = bytearray(model.data)
    attrs = case["attributes"]
    for key, values in (("POSITION", v), ("NORMAL", normals), ("TEXCOORD_0", uv)):
        attrs[key] = append(doc, binary, attrs[key], values)
    case["indices"] = append(doc, binary, case["indices"], f.reshape(-1, 1))
    add_origin(doc)
    save(model, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
