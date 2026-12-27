"""Score one shared animation bank in each numbered uniform at native resolution."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from merge_poses import write_glb
from spatial_review import review
from variant_glb import Model, check, pack


def uniform(src, donor, dest):
    if dest.resolve() in (src.resolve(), donor.resolve()):
        raise ValueError("Use a separate output")
    master = Model(src)
    other = Model(donor)
    check(master, other, donor.stem)
    doc = master.doc
    for field in ("materials", "images", "textures"):
        if doc[field] != other.doc[field]:
            raise ValueError(f"{donor}: different {field}")
    data = bytearray(master.data)
    for image in doc["images"]:
        index = image["bufferView"]
        payload = other.view(index)
        view = doc["bufferViews"][index]
        start = view.get("byteOffset", 0)
        end = start + view["byteLength"]
        padding = (view["byteLength"] - len(payload)) % 4
        shift = len(payload) + padding - view["byteLength"]
        for item in doc["bufferViews"]:
            if item.get("byteOffset", 0) >= end:
                item["byteOffset"] += shift
        data[start:end] = bytes(payload) + bytes(padding)
        view["byteLength"] = len(payload)
    dest.parent.mkdir(parents=True, exist_ok=True)
    write_glb(dest, doc, data)


def run(args):
    src, donor, out, root, prior = args
    folder = out / donor.stem
    uniform(src, donor, folder / donor.name)
    review(root, prior, folder, whole_bank=True, bank=donor.stem, facings=())
    return donor.stem


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--root", type=Path, default=Path("../phase2"))
    p.add_argument("--prior", type=Path, default=Path("../inverse"))
    p.add_argument("--jobs", type=int, default=2)
    a = p.parse_args()
    family = a.src.stem.rstrip("0123456789")
    others = sorted((a.root / "models").glob(family + "[0-9][0-9].glb"))
    donors = [path for path in others if path.name != a.src.name]
    pack([a.src, *donors], a.out / (family + ".glb"))
    with ProcessPoolExecutor(a.jobs) as pool:
        for name in pool.map(run, [(a.src, d, a.out, a.root, a.prior) for d in donors]):
            print("Scored", name, flush=True)
