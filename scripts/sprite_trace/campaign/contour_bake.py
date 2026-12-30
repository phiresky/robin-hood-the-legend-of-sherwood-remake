"""Bake calibrated sprites and compare whole actions at their native anchors.

Run from output/cast. Older packages supply metadata, the control render and
the original concealment effect. All other candidates come from the posed GLB.
"""

import argparse
import csv
import json
from collections import defaultdict
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np
from PIL import Image

import contour_grade
from batches import height
from carryfit import subset
from fastbake import STYLES, Fast
from pixel_bake import reference
from pixel_cast import read, transform
from pixel_shadow import _shadow
from reconstruct_pixels import compare
from reconstruct_score import _rendered
from roster import source


def packed(rgb, mask):
    rgba = np.empty((*mask.shape, 4), "u1")
    rgba[:, :, :3] = rgb
    rgba[:, :, 3] = 255
    data = rgba.view("<u4")[:, :, 0]
    data[~mask & ~_shadow(rgb)] = 0
    return data


def metrics(values):
    common, missing, extra, _, exact, error, xor, union, _ = np.asarray(
        values, dtype=float
    ).sum(0)
    area = max(1, common + missing + extra)
    return {
        "iou": common / area,
        "mae": error / max(1, 3 * common),
        "shadow": xor / max(1, union),
        "exact": exact / max(1, common),
        "loss": (missing + extra + error / 765) / area,
    }


def detached(name, ref):
    # A hanging or carried actor can have only the blue contour. A transition
    # to the next floor can start receiving light halfway through the action.
    if not any(
        word in name
        for word in (
            "BeingLifted",
            "BeingCarried",
            "BeingDropped",
            "ClimbingLadder",
            "ClimbingWall",
            "Jumping",
            "OnShoulders",
            "FromShoulders",
        )
    ):
        return False
    seen = False
    for rgb, mask, *_ in ref:
        if not mask.any():
            return False
        seen = True
        b = _shadow(rgb)
        p = np.pad(mask, 1)
        close = np.logical_or.reduce(
            [
                p[y : y + mask.shape[0], x : x + mask.shape[1]]
                for x in range(3)
                for y in range(3)
            ]
        )
        if np.count_nonzero(b & ~close) > max(6, mask.sum() * 0.02):
            return False
    return seen


def suspended_frames(name, refs, count):
    """Require evidence from all 16 views at the same native time."""
    result = set()
    for k in range(count):
        if not all((d, k) in refs for d in range(16)):
            continue
        if detached(name, (refs[d, k] for d in range(16))):
            result.add(k)
    return result


def encode(rgb):
    stream = BytesIO()
    Image.fromarray(rgb).save(stream, format="PNG", compress_level=1)
    return stream.getvalue()


def bake(bank, prior, root, model, *, paired=False):
    params = read(prior, bank, "light")
    apply = transform(params, read(prior, bank, "surface")["lighting"]["lut"])
    shadow = json.loads((root / "profiles" / (bank + ".json")).read_bytes())["shadow"]
    coeff = json.loads((root / "edge" / (bank + ".json")).read_bytes())["coeff"]
    actor, _ = subset(model, ("",))
    raster = Fast(bank, height(bank), 1, model=actor, style=STYLES[params["style"]])
    baseline = defaultdict(list)
    with (prior / "pixels" / (bank + ".csv")).open() as stream:
        r = csv.reader(stream)
        next(r)
        for row in r:
            baseline[row[0]].append(list(map(int, row[13:22])))
    src = source(bank)
    inputs = json.loads((src / "manifest.json").read_bytes())["profiles"][0]
    extra = (
        src,
        inputs,
        {
            (r["action_id"], r["direction"]): r
            for r in inputs["rows"]
            if r["direction"] >= 16
        },
    )
    dest = root / "incremental" / (bank + ".zip")
    dest.parent.mkdir(parents=True, exist_ok=True)
    records = {}
    with ZipFile(prior / "incremental" / dest.name) as old:
        first = old.namelist()[0]
        prefix = first.removesuffix("manifest.json") + "frames/"
        manifest = json.loads(old.read(first))
        profile = manifest["profiles"][0]
        groups = defaultdict(list)
        for row in profile["rows"]:
            groups[row["action"]].append(row)
        files = {}
        memo = {}
        for name, rows in groups.items():
            if name == "WaitingHidden":
                for row in rows:
                    for frame in row["frames"]:
                        files[frame["file"]] = old.read(prefix + frame["file"])
                continue
            count = max(len(r["frames"]) for r in rows)
            refs = {
                (r["direction"], k): reference(
                    bank, r["action_id"], r["direction"], k, extra
                )
                for r in rows
                for k in range(len(r["frames"]))
            }
            suspended = suspended_frames(name, refs, count)
            scores = []
            for k, matrix in enumerate(raster.matrices(name, count)):
                omit = k in suspended
                hidden = None
                if paired:
                    from paired_depth import cut, occlusion

                    hidden = occlusion(raster, matrix, name, k, root, prior)
                key = (
                    matrix.tobytes(),
                    omit,
                    (name, k) if hidden is not None else None,
                )
                if key not in memo:
                    poses = []
                    for d, frame in enumerate(
                        raster.render(
                            matrix, shadow=shadow, grounded=False if omit else None
                        )
                    ):
                        rgb, mask, x, y = _rendered(apply(frame) if apply else frame)
                        if coeff is not None:
                            rgb = contour_grade.apply(rgb, mask, coeff)
                        if hidden is not None:
                            rgb, mask = cut(rgb, mask, x, y, hidden[d])
                        filename = f"fit-{len(memo)}-{d}.png"
                        poses.append((filename, x, y, packed(rgb, mask), encode(rgb)))
                    memo[key] = poses
                for r in rows:
                    if k >= len(r["frames"]):
                        continue
                    d = r["direction"]
                    filename, x, y, pic, raw = memo[key][d % 16]
                    rgb, mask, u, v = refs[d, k]
                    scores.append(compare(packed(rgb, mask), pic, x - u, y - v))
                    files[filename] = raw
                    r["frames"][k].update(
                        file=filename,
                        offset_x=profile["center_x"] + x,
                        offset_y=profile["center_y"] + y,
                    )
            if len(scores) != len(baseline[name]):
                raise ValueError(name)
            records[name] = {
                "before": metrics(baseline[name]),
                "after": metrics(scores),
                "omit": len(suspended) == count,
                "suspended": sorted(suspended),
                "totals": np.sum(scores, axis=0).tolist(),
            }
        memo.clear()
        before = metrics([s for n in records for s in baseline[n]])
        after = metrics([r["totals"] for r in records.values()])
        report = {"before": before, "after": after, "clips": records}
        path = root / "results" / (bank + ".bake.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, indent=2))
        tmp = dest.with_suffix(".partial")
        with ZipFile(tmp, "w") as archive:
            archive.writestr(
                first, json.dumps(manifest, separators=(",", ":")), ZIP_DEFLATED
            )
            for name, data in files.items():
                archive.writestr(prefix + name, data)
        with ZipFile(tmp) as archive:
            if archive.testzip() is not None:
                raise ValueError(bank)
        tmp.replace(dest)
        print(bank, before, after, flush=True)
        return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("prior", type=Path)
    p.add_argument("root", type=Path)
    p.add_argument("banks", nargs="+")
    p.add_argument(
        "--paired",
        action="store_true",
        help="Depth-test lifts and drops against the staged carrier GLBs",
    )
    args = p.parse_args()
    for b in args.banks:
        bake(
            b,
            args.prior,
            args.root,
            args.root / "models" / (b + ".glb"),
            paired=args.paired,
        )
