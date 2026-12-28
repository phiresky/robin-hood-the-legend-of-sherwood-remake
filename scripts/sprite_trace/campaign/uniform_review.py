"""Score one shared animation bank in each numbered uniform at native resolution."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from inverse_texture import prepare
from merge_poses import write_glb
from pixel_cast import read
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
    src, donor, opt = args
    folder = opt.out / donor.stem
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / donor.name
    if dest.resolve() in (src.resolve(), donor.resolve()):
        raise ValueError("Use a fresh output directory")
    with TemporaryDirectory(dir=folder) as temp:
        trial = Path(temp) / donor.name
        if donor.name == src.name:
            copyfile(src, trial)
        else:
            if opt.halberd:
                from halberd import replace_pole

                revised = Path(temp) / "equipment" / donor.name
                revised.parent.mkdir()
                replace_pole(donor, revised)
                donor = revised
                if opt.meal:
                    from guard_meal import put

                    equipped = Path(temp) / "meal" / donor.name
                    equipped.parent.mkdir()
                    put(donor, equipped)
                    donor = equipped
            uniform(src, donor, trial)
        if opt.retexture:
            lighting = read(opt.prior, donor.stem, "light")
            lighting["lut"] = read(opt.prior, donor.stem, "surface")["lighting"]["lut"]
            scores = (
                opt.texture_scores / donor.stem / "scores.npz"
                if opt.texture_scores
                else None
            )
            prepare(donor.stem, trial, dest, lighting=lighting, scores=scores)
        else:
            trial.replace(dest)
    review(
        opt.root,
        opt.prior,
        folder,
        whole_bank=True,
        bank=donor.stem,
        facings=(),
        profile=src.stem if opt.shared_camera else None,
        paired=opt.paired,
    )
    return donor.stem


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--root", type=Path, default=Path("../phase2"))
    p.add_argument("--prior", type=Path, default=Path("../inverse"))
    p.add_argument("--jobs", type=int, default=2)
    p.add_argument(
        "--retexture",
        action="store_true",
        help="Refit each color's body texture against its own sprites",
    )
    p.add_argument(
        "--shared-camera",
        action="store_true",
        help="Use the master camera and shadow profile",
    )
    p.add_argument("--paired", action="store_true", help="Depth-test lifts and drops")
    p.add_argument(
        "--halberd",
        action="store_true",
        help="Match Guard A donors to the revised halberd mesh",
    )
    p.add_argument(
        "--meal", action="store_true", help="Match Guard A donors to the eating props"
    )
    p.add_argument(
        "--texture-scores",
        type=Path,
        help="Prior uniform review folder for wider, overlap-ranked texture sampling",
    )
    a = p.parse_args()
    if a.texture_scores and not a.retexture:
        p.error("--texture-scores requires --retexture")
    if a.meal and not a.halberd:
        p.error("--meal requires --halberd")
    family = a.src.stem.rstrip("0123456789")
    if a.halberd and family != "Guard A":
        p.error("--halberd requires a Guard A master")
    others = sorted((a.root / "models").glob(family + "[0-9][0-9].glb"))
    donors = [path for path in others if path.name != a.src.name]
    include_master = a.retexture or a.paired
    targets = ([a.src] if include_master else []) + donors
    with ProcessPoolExecutor(a.jobs) as pool:
        for name in pool.map(run, [(a.src, d, a) for d in targets]):
            print("Scored", name, flush=True)
    models = [a.out / d.stem / d.name for d in targets]
    if not include_master:
        models.insert(0, a.src)
    pack(models, a.out / (family + ".glb"))
