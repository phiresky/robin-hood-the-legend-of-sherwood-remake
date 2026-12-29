"""Pack a campaign GLB and optionally select its exact game-frame keys.

Frame selection follows the stored wait times. Sample intervals can vary even
within a clip. All mesh attributes, textures, material variants, bind matrices,
animation names and event metadata pass through unchanged.
"""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from merge_poses import write_glb

from scripts.third_person.actors import VARIANTS, Model


def game_keys(extras, times):
    """Select each native pose plus the final closing key by timestamp."""
    times = np.asarray(times).ravel()
    waits = np.array([r[0] for r in extras["frames"]], dtype=float)
    if not len(waits) or np.any(waits < 0) or not np.all(np.isfinite(waits)):
        raise ValueError("Invalid frame wait times")
    wanted = np.r_[0, np.cumsum(waits + 1)] / 25
    if len(times) < len(wanted) or not np.all(np.diff(times) > 0):
        raise ValueError("Missing or non-monotone sample times")
    # Match the first key within one tenth of a millisecond and reject
    # ambiguous matches. Time stamps are single precision in the export.
    ids = np.searchsorted(times, wanted - 1e-4)
    if (
        ids[0] != 0
        or ids[-1] != len(times) - 1
        or np.any(np.abs(times[ids] - wanted) > 1e-4)
        or np.any(np.searchsorted(times, wanted + 1e-4, side="right") != ids + 1)
    ):
        raise ValueError("The clip has no unique sample at each native frame")
    return ids


def mesh_refs(doc):
    for skin in doc["skins"]:
        yield skin, "inverseBindMatrices"
    for mesh in doc["meshes"]:
        for p in mesh["primitives"]:
            if "indices" in p:
                yield p, "indices"
            for attrs in [p["attributes"], *p.get("targets", [])]:
                for key in attrs:
                    yield attrs, key


def pack(model, native=False):
    """Retain live views, sharing only byte-identical animation arrays."""
    d = model.doc
    if (
        len(d["buffers"]) != 1
        or "uri" in d["buffers"][0]
        or set(d.get("extensionsUsed", [])) - {VARIANTS, "KHR_mesh_quantization"}
        or set(d.get("extensionsRequired", [])) - {VARIANTS, "KHR_mesh_quantization"}
        or any("sparse" in a for a in d["accessors"])
    ):
        raise ValueError("Expected an embedded campaign GLB with dense accessors")
    binary = bytearray()
    accessors = []
    views = []

    def store_view(old, data):
        if not len(data) or old.get("buffer", 0) != 0:
            raise ValueError("Invalid view")
        views.append(dict(old, byteOffset=len(binary), byteLength=len(data)))
        binary.extend(data)
        binary.extend(bytes(-len(binary) % 4))
        return len(views) - 1

    saved = {}

    def copy_view(i):
        if i not in saved:
            source = d["bufferViews"][i]
            block = model.view(i)
            if len(block) != source["byteLength"]:
                raise ValueError("Truncated buffer view")
            saved[i] = store_view(source, block)
        return saved[i]

    kept = {}
    for ref, key in mesh_refs(d):
        i = ref[key]
        if i not in kept:
            acc = d["accessors"][i]
            kept[i] = len(accessors)
            accessors.append(dict(acc, bufferView=copy_view(acc["bufferView"])))
        ref[key] = kept[i]

    for image in d["images"]:
        image["bufferView"] = copy_view(image["bufferView"])

    memo = {}

    def track(i, count, ids):
        src = d["accessors"][i]
        if src["componentType"] != 5126 or src["count"] != count:
            raise ValueError("Expected one float sample per time stamp")
        view = d["bufferViews"][src["bufferView"]]
        values = model.get(i)
        meta = {k: v for k, v in src.items() if k not in ("bufferView", "byteOffset")}
        if ids is not None:
            values = values[ids]
            meta["count"] = len(values)
            if "min" in src or "max" in src:
                meta.update(min=values.min(0).tolist(), max=values.max(0).tolist())
        if not np.isfinite(values).all():
            raise ValueError("Non-finite animation sample")
        data = values.tobytes()
        signature = (json.dumps(meta, sort_keys=True), data)
        if signature not in memo:
            memo[signature] = len(accessors)
            accessors.append(dict(meta, bufferView=store_view(view, data)))
        return memo[signature]

    for clip in d["animations"]:
        inputs = {s["input"] for s in clip["samplers"]}
        if len(inputs) != 1:
            raise ValueError(f"{clip['name']} has inconsistent times")
        times = model.get(inputs.pop()).ravel()
        ids = game_keys(clip["extras"], times)
        if not native or len(ids) == len(times):
            ids = None
        first = track(clip["samplers"][0]["input"], len(times), ids)
        for s in clip["samplers"]:
            if s.get("interpolation", "LINEAR") not in {"LINEAR", "STEP"}:
                raise ValueError("Unsupported animation interpolation")
            s["input"] = first
            s["output"] = track(s["output"], len(times), ids)
    if native:
        extras = d["asset"].get("extras", {})
        extras.pop("playbackSubdivisions", None)
        if not extras:
            d["asset"].pop("extras", None)
    d.update(bufferViews=views, accessors=accessors)
    return d, binary


def export(src, dst, *, native=False):
    if dst.resolve() == src.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the motion source intact")
    doc, binary = pack(Model(src), native)
    dst.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        staged = Path(tmp) / dst.name
        write_glb(staged, doc, binary)
        staged.replace(dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    parser.add_argument("--native", action="store_true")
    export(**vars(parser.parse_args()))
