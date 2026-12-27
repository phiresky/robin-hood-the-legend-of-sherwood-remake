"""Refine a frozen campaign snapshot. Run from output/cast with single-thread BLAS."""

import argparse
import json
import shutil
import tempfile
from pathlib import Path

import numpy as np
import pixel_light
from pixel_bake import bake
from reconstruct_light import grade
from reconstruct_score import evaluate


def read(root, bank, stage):
    return json.loads((root / "results" / f"{bank}.{stage}.json").read_bytes())


def transform(params, lut):
    if lut is not None:
        return pixel_light.resolve(np.array(lut, "u1"))
    return grade(**params["curve"]) if params["curve"] else None


def surface(bank, prior, root, work, *, lighting=None):
    if lighting:
        import inverse_shape as pixel_shape
        import inverse_texture as pixel_texture
    else:
        import pixel_shape
        import pixel_texture

    src = prior / "models" / f"{bank}.glb"
    params = read(lighting or prior, bank, "light")
    lut = read(prior, bank, "surface")["lighting"]["lut"] if lighting else None
    curve = transform(params, lut)
    best = (
        evaluate(bank, src, params["style"], transform=curve)
        if lighting
        else read(prior, bank, "bake")
    )
    log = {"baseline": best}
    if lighting:
        params["lut"] = lut
        (root / "results" / f"{bank}.light.json").write_text(json.dumps(params))
    shaped = work / "shape" / src.name
    shaped.parent.mkdir()
    fit = pixel_shape.prepare(bank, src, shaped)
    log["geometry"] = fit
    if fit["accepted"]:
        score = evaluate(bank, shaped, params["style"], transform=curve)
        log["geometryScore"] = score
        if score["iou"] > best["iou"] and score["score"] >= best["score"]:
            src, best = shaped, score
    log["shape"] = src == shaped
    texture = work / "color" / src.name
    texture.parent.mkdir()
    pixel_texture.prepare(bank, src, texture, lighting=params)
    score = evaluate(bank, texture, params["style"], transform=curve)
    log["textureScore"] = score
    if (
        score["rgb"] < best["rgb"]
        and score["score"] >= best["score"]
        and score["contrast"] <= best["contrast"] + 3
    ):
        src, best = texture, score
    log["texture"] = src == texture
    if lighting:
        log["lighting"] = {"lut": lut, "inherited": True}
    else:
        actions = json.loads((prior / "roster.json").read_bytes())[bank]["actions"]
        lighting = pixel_light.fit(bank, src, actions, params)
        log["lighting"] = lighting
        if lighting["strength"] is not None:
            score = evaluate(
                bank,
                src,
                params["style"],
                transform=pixel_light.resolve(np.array(lighting["lut"], "u1")),
            )
            log["lightingScore"] = score
            if (
                score["rgb"] < best["rgb"]
                and score["score"] > best["score"]
                and score["contrast"] <= best["contrast"] + 3
            ):
                best = score
            else:
                lighting["strength"] = None
        if lighting["strength"] is None:
            lighting["lut"] = None
    log["final"] = best
    dest = root / "surface" / src.name
    if src.parent == prior / "models":
        shutil.copyfile(src, dest)
    else:
        src.replace(dest)
    return log


def fit(bank, prior, root, work, *, lighting=None):
    import pixel_guard
    import pixel_mount

    if lighting:
        import inverse_arms as pixel_arms
        import inverse_pose as pixel_pose
        import inverse_shadow
        from reconstruct_pair import PREFIXES
    else:
        import pixel_arms
        import pixel_pose
        import pixel_shadow
    from repair_cast import refit

    src = root / "surface" / f"{bank}.glb"
    params = read(root if lighting else prior, bank, "light")
    if lighting:
        previous = read(prior, bank, "fit")["shadow"]
        shadow = inverse_shadow.fit(
            bank,
            src,
            params,
            previous=previous,
            transform=transform(params, params["lut"]),
        )
    else:
        shadow = pixel_shadow.fit(bank, src, params)
    dest = root / "trials" / src.name

    def move(who, clip, actor, tr, original):
        if lighting and clip.name in PREFIXES:
            # Synchronized hands, blades and passenger supports require both rigs.
            return
        if who.startswith("Knight"):
            pixel_mount.hook(who, clip, actor, tr, original)
        else:
            pixel_pose.hook(who, clip, actor, tr, original)
            pixel_arms.hook(who, clip, actor, tr, original)

    refit(src, dest, hook=move)
    verdict = pixel_guard.rejected(bank, src, dest)
    return {"shadow": shadow, "rejected": verdict}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--prior", type=Path, required=True)
    parser.add_argument(
        "--lighting",
        type=Path,
        help="Activate inverse refinement with the calibrated light directory",
    )
    parser.add_argument("stage", choices=["surface", "fit", "bake"])
    parser.add_argument("banks", nargs="+")
    args = parser.parse_args()
    prior, root = args.prior, args.root
    if prior.resolve() == root.resolve():
        parser.error("Choose a fresh destination")
    for folder in (
        "surface",
        "results",
        "models",
        "trials",
        "patch",
        "after",
        "decisions",
        "incremental",
    ):
        (root / folder).mkdir(exist_ok=True, parents=True)
    roster = (prior / "roster.json").read_bytes()
    catalog = root / "roster.json"
    if not catalog.exists():
        with tempfile.TemporaryDirectory(dir=root) as folder:
            temp = Path(folder) / catalog.name
            temp.write_bytes(roster)
            temp.replace(catalog)
    if catalog.read_bytes() != roster:
        parser.error("Mismatched campaign roster")
    names = json.loads(roster)
    for bank in args.banks:
        if bank not in names:
            parser.error(f"Unknown bank {bank}")
        dest = root / "results" / f"{bank}.{args.stage}.json"
        if dest.exists():
            continue
        with tempfile.TemporaryDirectory(dir=root) as work:
            data = {"surface": surface, "fit": fit, "bake": bake}[args.stage](
                bank, prior, root, Path(work), lighting=args.lighting
            )
            tmp = dest.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=2))
            tmp.replace(dest)
            print(bank, args.stage, flush=True)


if __name__ == "__main__":
    main()
