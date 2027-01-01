"""Keep the Archer's thin bow and arrow legible in a 57-pixel sprite."""

import argparse
from pathlib import Path

import numpy as np
from scripts.third_person.actors import Model, variant_names

import archer_stave as stave
from forest_palette import append
from merge_poses import write_glb

# Vertex offset in native pixels, followed by the display-space tint.
# A neutral channel has value 128. The cord needs a darker brown than
# the brightly lit wrap at the end of the wooden bow.
CORD = (0.175, (88, 72, 65))
PARTS = {
    stave.WOOD: (0.185, (122, 113, 111)),
    "Arrow": (0.174, (134, 119, 124)),
    "Upper string": CORD,
    "Lower string": CORD,
}


def build(src, dst):
    if dst.resolve() == src.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the full-size source intact")
    model = Model(src)
    doc = model.doc
    ids = {node.get("name"): i for i, node in enumerate(model.nodes)}
    if not set(PARTS).issubset(ids) or variant_names(doc, "Archer") != [
        f"Archer{i:02}" for i in range(6)
    ]:
        raise ValueError("Expected the Archer's six uniforms and articulated longbow")
    handle = ids["Bow"]
    expected = [
        ids[stave.joint(sign, j)]
        for sign, _ in stave.ENDS
        for j in range(1, len(stave.STATIONS))
    ]
    if doc["nodes"][handle].get("children") != expected:
        raise ValueError("Unexpected stave joints")
    extras = doc["asset"].setdefault("extras", {})
    if "spriteBow" in extras or "spriteView" in extras:
        raise ValueError("The Archer already has sprite settings")
    # All uniforms share the camera, sample pattern and light. Their
    # individual color response and ground shadow stay with each bank.
    extras["spriteView"] = {
        "camera": [33.625, 0, 0, 1, 1, 2],
        "light": [-45, 46, 0.28, 0.9],
    }
    extras["spriteBow"] = {
        "grip": handle,
        "bend": 0.36,
        "strings": [
            {
                "node": ids[part],
                "pin": [0, sign * stave.TIP, -stave.DEPTH],
                "length": 1.78,
            }
            for sign, part in stave.ENDS
        ],
    }
    data = bytearray(model.data)
    for name, (offset, tint) in PARTS.items():
        mesh = model.nodes[ids[name]]["mesh"]
        (primitive,) = doc["meshes"][mesh]["primitives"]
        material = primitive["material"]
        if (
            sum(
                part.get("material") == material
                for m in doc["meshes"]
                for part in m["primitives"]
            )
            != 1
        ):
            raise ValueError("Expected a dedicated material on " + name)
        attributes = doc["materials"][material].setdefault("extras", {})
        if "spriteOutset" in attributes:
            raise ValueError("Duplicate sprite offset")
        attributes["spriteOutset"] = offset * (1.78 / 57.0)
        append(doc, data, primitive, np.array(tint) / 128)
    dst.parent.mkdir(parents=True, exist_ok=True)
    write_glb(dst, doc, data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
