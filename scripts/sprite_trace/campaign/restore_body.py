"""Restore high-resolution character surfaces while retaining fitted animation and gear.

Run from output/cast with the repository on PYTHONPATH. The source directory
contains one clean body per named bank, including every numbered uniform.
"""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scripts.third_person.actors import VARIANTS, Model, material_index, variant_names

from merge_poses import write_glb


def body(model):
    (node,) = [n for n in model.nodes if "skin" in n]
    return model.doc["meshes"][node["mesh"]]["primitives"][0]


def check_rig(source, motion):
    """Allow appended joints and cloth panels, but never silently remap skin indices."""

    def names(m):
        return [m.nodes[i]["name"] for i in m.skin["joints"]]

    old = names(source)
    if old != names(motion)[: len(old)] or not np.array_equal(
        source.get(source.skin["inverseBindMatrices"]),
        motion.get(motion.skin["inverseBindMatrices"])[: len(old)],
    ):
        raise ValueError("Body and animation must share their bind skeleton")
    old_uv = source.get(body(source)["attributes"]["TEXCOORD_0"])
    current_uv = motion.get(body(motion)["attributes"]["TEXCOORD_0"])
    if not np.array_equal(old_uv, current_uv[: len(old_uv)]):
        raise ValueError("Body vertices or UV islands no longer correspond")


def surface(source, motion, edits, *, original_skin=False):
    """Keep the newer panel seams and any appended lining after the original vertices."""
    check_rig(source, motion)
    old = body(source)["attributes"]
    current = body(motion)["attributes"]
    fields = {"POSITION", "NORMAL", "TANGENT"}
    if fields & old.keys() != fields & current.keys():
        raise ValueError("Body surface attributes differ")
    if original_skin:
        if old.keys() != current.keys():
            raise ValueError("Body attribute mismatch")
        pairs = [(old[k], current[k]) for k in old]
        pairs.append((body(source)["indices"], body(motion)["indices"]))
        for src_id, dst_id in pairs:
            src = source.doc["accessors"][src_id]
            dst = motion.doc["accessors"][dst_id]
            sv, dv = src["bufferView"], dst["bufferView"]
            if src.get("byteOffset", 0) or dst.get("byteOffset", 0) or dv in edits:
                raise ValueError("Expected independent accessors")
            motion.doc["accessors"][dst_id] = dict(src, bufferView=dv)
            edits[dv] = source.view(sv)
        return
    for name in sorted(fields & old.keys()):
        src = source.doc["accessors"][old[name]]
        dst = motion.doc["accessors"][current[name]]
        if (
            any(
                src.get(k, False) != dst.get(k, False)
                for k in ("type", "componentType", "normalized")
            )
            or src["count"] > dst["count"]
        ):
            raise ValueError(f"Incompatible {name} attributes")
        sv, dv = src["bufferView"], dst["bufferView"]
        block = source.view(sv)
        original = motion.view(dv)
        if (
            src.get("byteOffset", 0)
            or dst.get("byteOffset", 0)
            or len(block) * dst["count"] != len(original) * src["count"]
        ):
            raise ValueError(f"Expected contiguous {name} views")
        if dv in edits:
            raise ValueError(f"Shared body view for {name}")
        edits[dv] = bytes(block) + bytes(original[len(block) :])
        if "min" in dst or "max" in dst or name == "POSITION":
            dtype = {5120: "i1", 5121: "u1", 5122: "<i2", 5123: "<u2", 5126: "<f4"}[
                dst["componentType"]
            ]
            values = np.frombuffer(edits[dv], dtype=dtype).reshape(dst["count"], -1)
            dst.update(min=values.min(0).tolist(), max=values.max(0).tolist())


def base_color(model, material):
    pbr = model.doc["materials"][material]["pbrMetallicRoughness"]
    slot = pbr["baseColorTexture"]
    if slot.get("texCoord", 0) != 0:
        raise ValueError("Expected the first UV set")
    tex = model.doc["textures"][slot["index"]]
    return model.doc["images"][tex["source"]]


def uniform_maps(model, group):
    """Check that the numbered uniforms share a surface map and have separate albedos."""
    doc = model.doc
    if variant_names(doc, group) != [f"{group}{i:02}" for i in range(6)]:
        raise ValueError(f"Expected the six {group} uniforms in order")
    p = body(model)
    if any(key.startswith("_SPRITE_TINT") for key in p["attributes"]):
        raise ValueError("This body already has a sprite palette")
    indices = [material_index(doc, p, i) for i in range(6)]
    if indices[0] != p["material"]:
        raise ValueError(f"Expected {group}00 as the default")
    colors = [base_color(model, i) for i in indices]
    surfaces = set()
    for i in indices:
        mat = doc["materials"][i]
        if "spriteTintSlot" in mat.get("extras", {}):
            raise ValueError("Uniform already has a sprite palette")
        slot = mat["pbrMetallicRoughness"]["metallicRoughnessTexture"]
        if slot.get("texCoord", 0) != 0:
            raise ValueError("Expected the first UV set for the metal map")
        surfaces.add(doc["textures"][slot["index"]]["source"])
    if len(surfaces) != 1 or len({c["bufferView"] for c in colors}) != 6:
        raise ValueError("Expected independent uniforms and shared plate mask")
    plate = doc["images"][surfaces.pop()]
    if any(c["bufferView"] == plate["bufferView"] for c in colors):
        raise ValueError("A uniform shares the metal map")
    return indices, colors, plate


def copy_color(source, motion, material, edits):
    old = base_color(source, body(source)["material"])
    new = base_color(motion, material)
    data = source.view(old["bufferView"])
    view = new["bufferView"]
    if view in edits and (data != edits[view] or old["mimeType"] != new["mimeType"]):
        raise ValueError("Distinct uniforms share one destination texture")
    new["mimeType"] = old["mimeType"]
    edits[view] = data


def compile_views(model, edits):
    """Repack views so replacing an image does not leave a second embedded atlas."""
    result = bytearray()
    for i, view in enumerate(model.doc["bufferViews"]):
        block = edits[i] if i in edits else model.view(i)
        if len(block) == 0 or (i not in edits and len(block) != view["byteLength"]):
            raise ValueError(f"Truncated view {i}")
        view.update(byteOffset=len(result), byteLength=len(block))
        result.extend(block)
        result.extend(bytes(-len(result) % 4))
    return result


def build(path, originals, output, *, original_skin=False):
    motion = Model(path)
    uniform = VARIANTS in motion.doc.get("extensions", {})
    names = variant_names(motion.doc, path.stem) if uniform else [path.stem]
    sources = [originals / (bank + ".glb") for bank in names]
    if output.resolve() in {p.resolve() for p in [path, *sources]} or (
        output.exists() and any(output.samefile(p) for p in [path, *sources])
    ):
        raise ValueError("Use a separate output for the restored character")
    edits = {}
    for i, p in enumerate(sources):
        source = Model(p)
        if i == 0:
            surface(source, motion, edits, original_skin=original_skin)
            copy_color(source, motion, body(motion)["material"], edits)
        if uniform:
            if i:
                check_rig(source, motion)
            mappings = body(motion)["extensions"][VARIANTS]["mappings"]
            (mat,) = [entry["material"] for entry in mappings if i in entry["variants"]]
            copy_color(source, motion, mat, edits)
    binary = compile_views(motion, edits)
    output.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        staged = Path(tmp) / output.name
        write_glb(staged, motion.doc, binary)
        staged.replace(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("originals", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--original-skin",
        action="store_true",
        help="Restore the original topology and weights too. Added finger and cloth joints will not deform this body.",
    )
    build(**vars(parser.parse_args()))
