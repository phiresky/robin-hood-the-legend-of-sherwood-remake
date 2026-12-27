"""Pack numbered soldier uniforms as KHR_materials_variants on one animated rig.

From output/cast with the repository on PYTHONPATH:
  python "$tools/variant_glb.py" ../inverse/models ../inverse/shared \
    --override "Guard B" ../lift/models

The first numbered bank is the default geometry, skin and motion. The other
banks contribute compatible materials only. Unaware viewers show the default.
"""

import argparse
import hashlib
from collections import defaultdict
from copy import deepcopy
from filecmp import cmp
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from merge_poses import write_glb

from scripts.third_person.actors import Model

EXT = "KHR_materials_variants"


def primitives(model):
    """Match skinned body and rigid props even when body names vary by bank."""
    result = {}
    for node in model.nodes:
        if "mesh" not in node:
            continue
        name = None if "skin" in node else node["name"]
        for i, prim in enumerate(model.doc["meshes"][node["mesh"]]["primitives"]):
            if (name, i) in result:
                raise ValueError(f"Ambiguous primitive {name}/{i}")
            result[name, i] = prim
    return result


def check(master, other, bank):
    def clips(model):
        return [(a["name"], a["extras"]) for a in model.doc["animations"]]

    if clips(master) != clips(other):
        raise ValueError(f"{bank}: animation metadata mismatch")
    if master.doc.get("samplers") != other.doc.get("samplers"):
        raise ValueError(f"{bank}: incompatible texture sampler table")
    a, b = primitives(master), primitives(other)
    if a.keys() != b.keys():
        raise ValueError(f"{bank}: different mesh parts")
    for key, p in a.items():
        q = b[key]
        if p.get("mode", 4) != q.get("mode", 4) or not np.array_equal(
            master.get(p["indices"]), other.get(q["indices"])
        ):
            raise ValueError(f"{bank}/{key}: incompatible triangles")
        # A material switch cannot replace vertex colors, UVs or skin weights.
        # Keep all master deformation data, but check every color/UV attribute.
        x, y = p["attributes"], q["attributes"]
        for attr in x.keys() | y.keys():
            if attr.startswith(("TEXCOORD_", "COLOR_")) and (
                attr not in x
                or attr not in y
                or not np.array_equal(master.get(x[attr]), other.get(y[attr]))
            ):
                raise ValueError(f"{bank}/{key}: incompatible {attr}")


def image_key(model, im):
    return im["mimeType"], hashlib.sha256(model.view(im["bufferView"])).digest()


def intern(table, item):
    if item not in table:
        table.append(item)
    return table.index(item)


def pack(paths, output, *, verify=False):
    if len(paths) < 2 or len({p.stem for p in paths}) != len(paths):
        raise ValueError("Supply at least two distinct numbered banks")
    if output.resolve() in {p.resolve() for p in paths}:
        raise ValueError("Choose a separate output")
    master = Model(paths[0])
    doc = master.doc
    if doc.get("extensionsUsed"):
        raise ValueError("Expected plain campaign GLBs")
    data = bytearray(master.data)
    images = {image_key(master, im): i for i, im in enumerate(doc["images"])}
    parts = primitives(master)
    choices = {k: defaultdict(list) for k in parts}
    for idx, path in enumerate(paths):
        model = master if not idx else Model(path)
        if model.doc.get("extensionsUsed"):
            raise ValueError(f"{path}: unsupported source extensions")
        check(master, model, path.stem)
        for key, prim in primitives(model).items():
            material = deepcopy(model.doc["materials"][prim["material"]])
            for block in (material, material["pbrMetallicRoughness"]):
                for label, slot in block.items():
                    if not label.endswith("Texture"):
                        continue
                    if f"TEXCOORD_{slot.get('texCoord', 0)}" not in prim["attributes"]:
                        raise ValueError(f"{path}/{key}: missing UV coordinates")
                    tex = deepcopy(model.doc["textures"][slot["index"]])
                    im = model.doc["images"][tex["source"]]
                    digest = image_key(model, im)
                    if digest not in images:
                        blob = model.view(im["bufferView"])
                        view = len(doc["bufferViews"])
                        doc["bufferViews"].append(
                            {
                                "buffer": 0,
                                "byteOffset": len(data),
                                "byteLength": len(blob),
                            }
                        )
                        data.extend(blob)
                        data.extend(bytes(-len(data) % 4))
                        images[digest] = len(doc["images"])
                        doc["images"].append(dict(im, bufferView=view))
                    tex["source"] = images[digest]
                    slot["index"] = intern(doc["textures"], tex)
            material_id = intern(doc["materials"], material)
            choices[key][material_id].append(idx)
    doc["extensionsUsed"] = [EXT]
    doc["extensions"] = {EXT: {"variants": [{"name": p.stem} for p in paths]}}
    for key, options in choices.items():
        if len(options) == 1:
            continue
        parts[key]["extensions"] = {
            EXT: {
                "mappings": [
                    {"material": material, "variants": indices}
                    for material, indices in options.items()
                ]
            }
        }
    if not any(len(options) > 1 for options in choices.values()):
        raise ValueError(f"{output}: no distinct uniform materials")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        result = Path(tmp) / output.name
        write_glb(result, doc, data)
        if verify:
            if not cmp(result, output, shallow=False):
                raise ValueError(f"{output}: rebuild differs from the shared GLB")
        else:
            result.replace(output)
    print(
        f"{output.name}: {len(paths)} uniforms, {len(images)} images, {len(doc['animations'])} clips",
        flush=True,
    )


if __name__ == "__main__":
    from variant_audit import families

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--family", action="append")
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Check a rebuild byte for byte without replacing the output",
    )
    parser.add_argument(
        "--override", action="append", nargs=2, metavar=("FAMILY", "MODELS")
    )
    args = parser.parse_args()
    roots = dict(args.override or [])
    groups = {family: banks for family, banks in families().items() if len(banks) > 1}
    unknown = (set(args.family or []) | roots.keys()) - groups.keys()
    if unknown:
        parser.error(f"Unknown numbered family {sorted(unknown)}")
    for family in args.family or sorted(groups):
        folder = Path(roots.get(family, args.models))
        pack(
            [folder / (bank + ".glb") for bank in groups[family]],
            args.output / (family + ".glb"),
            verify=args.verify,
        )
