"""Stage evidence-based appearance and motion updates from a campaign snapshot.

Run from output/cast with the repository and this folder on PYTHONPATH.
The source snapshot needs models/, after/, roster.json and calibrated.json.
"""

import argparse
import csv
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from reconstruct_light import fit, grade
from reconstruct_score import evaluate


def shape(bank, prior, root, style):
    import reconstruct_shape

    src = prior / "models" / (bank + ".glb")
    target = root / "fit" / src.name
    baseline = evaluate(bank, src, style)
    log = reconstruct_shape.prepare(bank, src, target)
    measured = evaluate(bank, target, style) if log["accepted"] else baseline
    use = (
        log["accepted"]
        and measured["iou"] > baseline["iou"]
        and measured["score"] >= baseline["score"] - 0.0005
    )
    if not use:
        shutil.copyfile(src, target)
    return {"baseline": baseline, "fit": log, "shape": measured, "use_shape": use}


def color(bank, prior, root, style):
    import reconstruct_color

    src = root / "fit" / (bank + ".glb")
    log = json.loads((root / "results" / (bank + ".shape.json")).read_bytes())
    original = log["shape"] if log["use_shape"] else log["baseline"]
    actions = json.loads((prior / "roster.json").read_bytes())[bank]["actions"]
    target = root / "surface" / src.name
    if not any(
        n in actions
        for n in reconstruct_color.ALTERNATE_POSES.get(bank, reconstruct_color.POSES)
    ):
        target.hardlink_to(src)
        return {"use_color": False, "color": original}
    reconstruct_color.prepare(bank, src, target, style=style)
    measured = evaluate(bank, target, style)
    use = measured["score"] > original["score"] and measured["rgb"] < original["rgb"]
    if not use:
        target.unlink()
        target.hardlink_to(src)
    return {"use_color": use, "color": measured}


def light(bank, prior, root, style):
    src = root / "surface" / (bank + ".glb")
    log = json.loads((root / "results" / (bank + ".color.json")).read_bytes())
    original = log["color"] if log["use_color"] else evaluate(bank, src, style)
    actions = json.loads((prior / "roster.json").read_bytes())[bank]["actions"]
    best = {"style": style, "curve": None, "metrics": original}
    for preset in ("sharp", "calibrated"):
        params = fit(bank, src, actions, preset)
        if params is None:
            continue
        measured = evaluate(bank, src, preset, transform=grade(**params))
        if (
            measured["score"] > best["metrics"]["score"] + 0.00025
            and measured["rgb"] <= original["rgb"] + 0.15
            and measured["contrast"] <= original["contrast"] + 0.5
        ):
            best = {"style": preset, "curve": params, "metrics": measured}
    return dict(**best, original=original)


def articulate(bank, prior, root, style):
    import reconstruct_bow
    import reconstruct_chain
    import reconstruct_cloth
    import reconstruct_mount
    import reconstruct_pair
    import reconstruct_sheath

    src = root / "surface" / (bank + ".glb")
    stages = []
    if bank.startswith("Knight"):
        stages.append(reconstruct_mount)
    elif bank not in {"Longchamp Dead", "Mendicant"}:
        stages.append(reconstruct_pair)
    if bank in reconstruct_sheath.BANKS:
        stages.append(reconstruct_sheath)
    if bank in reconstruct_bow.BANKS:
        stages.append(reconstruct_bow)
    if bank in {"Scatlock", "WillScarlet"}:
        stages.append(reconstruct_chain)
    if bank in reconstruct_cloth.BANKS:
        stages.append(reconstruct_cloth)
    with TemporaryDirectory(dir=root) as tmp:
        for module in stages:
            dest = Path(tmp) / module.__name__ / src.name
            dest.parent.mkdir()
            if module is reconstruct_pair:
                module.prepare(bank, src, dest, baseline=prior / "models")
            else:
                module.prepare(bank, src, dest)
            src = dest
        target = root / "models" / src.name
        if stages:
            src.replace(target)
        else:
            target.hardlink_to(src)
    return {"stages": [m.__name__ for m in stages]}


def bake(bank, prior, root, style):
    import frame_audit
    from review_cast import bake_edits, group, metrics

    report = bank + ".csv"
    folder = f"Cast {bank}.rhs.d"
    base = prior / "patch" / folder
    if not (base / "manifest.json").exists():
        base = prior.parent / "audit" / "base" / folder
    dest = root / "patch" / folder
    model = root / "models" / (bank + ".glb")
    params = json.loads((root / "results" / (bank + ".light.json")).read_bytes())
    transform = grade(**params["curve"]) if params["curve"] else None
    before = group(prior / "after" / report)
    bake_edits(
        bank,
        base,
        model,
        dest,
        before,
        "recast",
        style=params["style"],
        transform=transform,
    )
    frame_audit.measure(bank, dest, Path("CastViewer"), root / "after" / report)
    after = group(root / "after" / report)
    if before.keys() != after.keys():
        raise ValueError(f"{bank}: clip mismatch")
    with (root / "decisions" / report).open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "action",
                "accepted",
                "poses",
                "iou0",
                "iou1",
                "extent0",
                "extent1",
                "max0",
                "max1",
            ]
        )
        for name, rows in after.items():
            if [r[:4] for r in rows] != [r[:4] for r in before[name]]:
                raise ValueError(f"{bank}/{name}: changed sprite timing")
            scores = zip(metrics(before[name]), metrics(rows), strict=True)
            writer.writerow(
                [
                    name,
                    1,
                    len({r[2] for r in rows}),
                    *(v for pair in scores for v in pair),
                ]
            )
    result = evaluate(bank, model, params["style"], transform=transform)
    (root / ("changed-" + report)).touch()
    (root / ("complete-" + bank)).touch()
    return result


def pack(bank, prior, root, style):
    """Produce the same per-bank archive used by the exhaustive pixel review."""
    from zipfile import ZIP_DEFLATED, ZipFile

    from campaignpack import concealment, inspect_bank, published

    art, manifest, files, count = inspect_bank(bank, root / "patch")
    manifest, foliage = concealment(bank, manifest)
    prefix = f"Data/Characters/{published(bank)}.rhs.d/"
    archive = root / "incremental" / (bank + ".zip")
    archive.parent.mkdir(exist_ok=True)
    tmp = archive.with_suffix(".partial")
    with ZipFile(tmp, "w") as out:
        out.writestr(prefix + "manifest.json", manifest, ZIP_DEFLATED)
        for file in sorted(set(files) | set(foliage)):
            raw = (
                foliage[file]
                if file in foliage
                else (art / "frames" / file).read_bytes()
            )
            out.writestr(prefix + "frames/" + file, raw)
    with ZipFile(tmp) as check:
        bad = check.testzip()
        if bad is not None:
            raise ValueError(f"{bank}: corrupt archive member {bad}")
    tmp.replace(archive)
    return {"frames": count, "files": len(files) + len(foliage)}


STAGES = {
    "shape": shape,
    "color": color,
    "light": light,
    "articulate": articulate,
    "bake": bake,
    "pack": pack,
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prior", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("stage", choices=STAGES)
    parser.add_argument("banks", nargs="*", help="Defaults to the full roster")
    args = parser.parse_args()
    prior, root = args.prior, args.root
    if root.resolve() == prior.resolve():
        parser.error("Use a fresh destination")
    for folder in (
        "fit",
        "surface",
        "results",
        "models",
        "decisions",
        "after",
        "patch",
    ):
        (root / folder).mkdir(exist_ok=True, parents=True)
    calibrated = json.loads((prior / "calibrated.json").read_bytes())
    roster = json.loads((prior / "roster.json").read_bytes())
    for name in ("roster.json", "calibrated.json"):
        if not (root / name).exists():
            shutil.copyfile(prior / name, root / name)
    for bank in args.banks or roster:
        if bank not in roster:
            parser.error(f"Unknown character bank {bank!r}")
        style = "calibrated" if bank in calibrated else "sharp"
        result = root / "results" / (bank + "." + args.stage + ".json")
        if result.exists():
            continue
        data = STAGES[args.stage](bank, prior, root, style)
        tmp = result.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2))
        tmp.replace(result)
        print(bank, args.stage, flush=True)


if __name__ == "__main__":
    main()
