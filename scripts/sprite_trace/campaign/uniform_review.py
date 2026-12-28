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


def image_payload(image, source, model):
    """Keep texture slots fixed while allowing JPEG and PNG uniforms."""
    if "bufferView" not in image or "bufferView" not in source:
        raise ValueError("Expected embedded uniform images")
    if dict(image, mimeType=None) != dict(source, mimeType=None):
        raise ValueError("Uniform image layout differs")
    signatures = {"image/png": b"\x89PNG\r\n\x1a\n", "image/jpeg": b"\xff\xd8"}
    mime = source["mimeType"]
    payload = model.view(source["bufferView"])
    if mime not in signatures or not bytes(payload[:8]).startswith(signatures[mime]):
        raise ValueError(f"Unexpected image encoding for {mime}")
    image["mimeType"] = mime
    return payload


def uniform(src, donor, dest):
    if dest.resolve() in (src.resolve(), donor.resolve()):
        raise ValueError("Use a separate output")
    master = Model(src)
    other = Model(donor)
    check(master, other, donor.stem)
    doc = master.doc
    for field in ("materials", "textures"):
        if doc[field] != other.doc[field]:
            raise ValueError(f"{donor}: different {field}")
    data = bytearray(master.data)
    for image, source in zip(doc["images"], other.doc["images"], strict=True):
        payload = image_payload(image, source, other)
        index = image["bufferView"]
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
    previous = (
        opt.texture_source / donor.stem / donor.name if opt.texture_source else None
    )
    folder = opt.out / donor.stem
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / donor.name
    if dest.resolve() in (src.resolve(), donor.resolve()) or (
        previous and previous.resolve() == dest.resolve()
    ):
        raise ValueError("Use a fresh output directory")
    with TemporaryDirectory(dir=folder) as temp:
        trial = Path(temp) / donor.name
        if previous:
            # Fit on the earlier rig to keep texture and motion experiments
            # independent, then transfer just its images to the new master.
            if opt.retexture:
                fit_texture(previous, trial, opt)
                previous = trial
            if opt.finish_stock or opt.ale_bottle or opt.archer_gear:
                equipped = Path(temp) / "equipment" / donor.name
                uniform(src, previous, equipped)
                if opt.archer_gear:
                    from archer_finish import tint

                    tint(equipped, dest)
                elif opt.finish_stock:
                    from stock_finish import finish

                    finish(equipped, dest)
                else:
                    from stock_bottle import put

                    put(equipped, dest)
            else:
                uniform(src, previous, dest)
        elif donor.name == src.name:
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
        if not previous:
            if opt.retexture:
                fit_texture(trial, dest, opt)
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


def fit_texture(src, dest, opt):
    lighting = read(opt.prior, src.stem, "light")
    lighting["lut"] = read(opt.prior, src.stem, "surface")["lighting"]["lut"]
    scores = (
        opt.texture_scores / src.stem / "scores.npz" if opt.texture_scores else None
    )
    prepare(
        src.stem,
        src,
        dest,
        lighting=lighting,
        scores=scores,
        exclude=opt.hold_out,
        interior_weighting=opt.interior_weighting,
        fine_tune=opt.fine_tune,
    )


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
    p.add_argument(
        "--interior-weighting",
        action="store_true",
        help="During texture fitting, downweight silhouette edges and sample more poses",
    )
    p.add_argument(
        "--fine-tune",
        action="store_true",
        help="Refine an existing texture on a denser UV grid with lower contrast gain",
    )
    p.add_argument("--paired", action="store_true", help="Depth-test lifts and drops")
    equipment = p.add_mutually_exclusive_group()
    equipment.add_argument(
        "--archer-gear",
        action="store_true",
        help="Calibrate the quiver, grip and string after transferring the uniform",
    )
    equipment.add_argument(
        "--finish-stock",
        action="store_true",
        help="Apply crossbow geometry and vertex colors after transferring each uniform",
    )
    equipment.add_argument(
        "--ale-bottle", action="store_true", help="Equip the fitted pickup motion"
    )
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
    p.add_argument(
        "--texture-source",
        type=Path,
        help="Reuse a previous review's per-uniform GLBs, including the master",
    )
    p.add_argument(
        "--hold-out",
        nargs="+",
        default=(),
        help="Exclude these clips and matching poses from texture fitting",
    )
    a = p.parse_args()
    if a.fine_tune and not (a.interior_weighting and a.texture_scores):
        p.error("--fine-tune requires --interior-weighting and --texture-scores")
    if a.interior_weighting and not a.retexture:
        p.error("--interior-weighting requires --retexture")
    if a.hold_out and not a.texture_scores:
        p.error("--hold-out requires --texture-scores")
    if a.texture_source and a.halberd:
        p.error("Use matching halberd meshes in the supplied texture source")
    if a.texture_scores and not a.retexture:
        p.error("--texture-scores requires --retexture")
    if a.meal and not a.halberd:
        p.error("--meal requires --halberd")
    family = a.src.stem.rstrip("0123456789")
    if a.ale_bottle and (
        family not in ("Guard A", "Guard B", "Crossbowman", "Soldier A", "Archer")
        or not a.texture_source
    ):
        p.error(
            "--ale-bottle requires an archer, guard, crossbowman or shield soldier and --texture-source"
        )
    if a.archer_gear and (family != "Archer" or not a.texture_source):
        p.error("--archer-gear requires an Archer master and --texture-source")
    if a.finish_stock and (family != "Crossbowman" or not a.texture_source):
        p.error("Crossbow equipment requires a Crossbowman master and --texture-source")
    if a.halberd and family != "Guard A":
        p.error("--halberd requires a Guard A master")
    others = sorted((a.root / "models").glob(family + "[0-9][0-9].glb"))
    donors = [path for path in others if path.name != a.src.name]
    include_master = a.retexture or a.paired or bool(a.texture_source)
    targets = ([a.src] if include_master else []) + donors
    with ProcessPoolExecutor(a.jobs) as pool:
        for name in pool.map(run, [(a.src, d, a) for d in targets]):
            print("Scored", name, flush=True)
    models = [a.out / d.stem / d.name for d in targets]
    if not include_master:
        models.insert(0, a.src)
    pack(models, a.out / (family + ".glb"))
