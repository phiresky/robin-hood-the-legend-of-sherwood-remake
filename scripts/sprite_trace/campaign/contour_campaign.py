"""Fit, package and independently measure selected banks in a fresh directory."""

import argparse
import json
from pathlib import Path

import contour_grade
import contour_shape
import refine_albedo
import renderer_profile
from contour_release import release
from pixel_cast import read, transform
from reconstruct_pixels import audit
from reconstruct_report import check_package


def prepare(bank, prior, root):
    name = bank + ".glb"
    model = root / "models" / name
    shape = root / "geometry" / name
    if model.exists() or (root / ("complete-" + bank)).exists():
        raise FileExistsError(model)
    result = contour_shape.prepare(bank, prior / "models" / name, shape)
    shape.with_suffix(".json").write_text(json.dumps(result, indent=2))
    refine_albedo.prepare(bank, prior, root, models=shape.parent)
    params = read(prior, bank, "light")
    previous = read(prior, bank, "fit")["shadow"]
    apply = transform(params, read(prior, bank, "surface")["lighting"]["lut"])
    profile = renderer_profile.calibrate(bank, model, params, previous, apply)
    for folder, data in [
        ("profiles", profile),
        ("edge", contour_grade.fit(bank, prior)),
    ]:
        dest = root / folder / (bank + ".json")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(data, indent=2))


def verify(bank, prior, root):
    import csv

    dest = root / "pixels" / (bank + ".csv")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".partial")
    with tmp.open("w", newline="") as stream:
        count = audit(bank, prior, root, stream)
    totals = [0] * 18
    with tmp.open() as stream:
        rows = csv.reader(stream)
        next(rows)
        for action, _d, _k, _ticks, *row in rows:
            if action != "WaitingHidden":
                totals = [a + int(b) for a, b in zip(totals, row, strict=True)]
    decision = read(root, bank, "bake")
    check_package(bank, totals[:9], totals[9:], decision["accepted"])
    tmp.replace(dest)
    print(bank, count, "frames audited", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prior", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("banks", nargs="*")
    args = parser.parse_args()
    prior, root = args.prior, args.root
    if root.resolve() == prior.resolve():
        parser.error("Use a new staging folder")
    roster = (prior / "roster.json").read_bytes()
    names = json.loads(roster)
    if set(args.banks) - names.keys():
        parser.error("Unknown bank")
    root.mkdir(exist_ok=True, parents=True)
    target = root / "roster.json"
    if target.exists() and target.read_bytes() != roster:
        parser.error("Different baseline roster")
    target.write_bytes(roster)
    for bank in args.banks or sorted(names):
        prepare(bank, prior, root)
        release(bank, prior, root)
        verify(bank, prior, root)
