"""Render both motions with identical materials, then keep whole verified clips."""

import csv
import json
import shutil
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

import frame_audit
import numpy as np
import pixel_guard
from batches import height
from carryfit import subset
from fastbake import STYLES, Fast
from fidelity import load
from PIL import Image
from pixel_light import resolve
from reconstruct_cast import pack
from reconstruct_light import grade
from reconstruct_score import _place, _reference, _rendered
from repair_cast import save
from review_cast import group, metrics
from roster import source


def measure(ref, frame, *, shadow=False):
    image = _rendered(frame)
    (a, sa), (b, sb) = _place((ref, image))
    same = a & b
    union = np.count_nonzero(a | b)
    common = np.count_nonzero(same)
    rgb = ref[0][same[sa]].astype("i2") - image[0][same[sb]]
    error = np.abs(rgb).sum()
    metrics = (
        (union - common + error / 765) / max(1, union),
        common / max(1, union),
        common,
        union,
        int(error),
    )

    if not shadow:
        return metrics
    from pixel_shadow import _shadow

    a[sa] = _shadow(ref[0])
    b[sb] = _shadow(image[0])
    return (*metrics, np.count_nonzero(a ^ b), np.count_nonzero(a | b))


def choose(base, trial):
    """In addition to the clip mean, bound outliers at each key and heading."""
    gain = base[:, :, 0] - trial[:, :, 0]
    if gain.mean() < 0.00015:
        return "foreground loss"
    if trial[:, :, 1].mean() < base[:, :, 1].mean():
        return "silhouette"
    if gain.mean(1).min() < -0.012 or gain.min() < -0.075:
        return "outlier"
    return ""


def reference(bank, action, d, k, extra):
    if d < 16:
        return _reference(bank, action, d, k)
    folder, profile, entries = extra
    row = entries[action, d]
    frame = row["frames"][k]
    x, y = [frame["offset_" + t] - profile["center_" + t] for t in "xy"]
    rgba, mask = load(folder / row["path"] / frame["file"])
    return rgba[:, :, :3], mask, int(x), int(y)


def bake(bank, prior, root, work, *, lighting=None):
    def read(base, name):
        return json.loads((base / "results" / f"{bank}.{name}.json").read_bytes())

    params = read(root if lighting else prior, "light")
    surface = read(root, "surface")
    result = read(root, "fit")
    verdict = result["rejected"]
    shadow = result["shadow"]
    lut = surface["lighting"]["lut"]
    transform = (
        resolve(np.array(lut, dtype="u1"))
        if lut
        else grade(**params["curve"])
        if params["curve"]
        else lambda f: f
    )
    path = root / "surface" / (bank + ".glb")
    proposed = root / "trials" / path.name
    target = root / "models" / path.name
    changed = json.loads(proposed.with_suffix(".json").read_bytes())
    base, original = subset(path, ("",))
    actor, doc = subset(proposed, ("",))
    raster = Fast(bank, height(bank), 1, model=actor, style=STYLES[params["style"]])
    old_clips = {clip.name: clip for clip in base.a.animations}
    new_clips = raster.clips
    folder = f"Cast {bank}.rhs.d"
    patch = work / "patch" / folder
    images = patch / "frames"
    images.mkdir(parents=True)
    manifest = json.loads((prior / "patch" / folder / "manifest.json").read_bytes())
    profile = manifest["profiles"][0]
    groups = defaultdict(list)
    for row in profile["rows"]:
        groups[row["action"]].append(row)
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
    cache = {}
    chosen = set()
    report = {}
    totals = {}
    before = group(prior / "after" / (bank + ".csv"))
    with (prior / "pixels" / (bank + ".csv")).open() as stream:
        rows = csv.reader(stream)
        next(rows)
        baseline = np.sum(
            [list(map(int, r[13:21])) for r in rows if r[0] != "WaitingHidden"], axis=0
        )

    @lru_cache(maxsize=60)
    def render(key):
        matrix = np.frombuffer(key, dtype="f").reshape(-1, 4, 4)
        return tuple(transform(f) for f in raster.render(matrix, shadow=shadow))

    def test(name, model, clips):
        raster.m = model
        raster.clips = clips
        rows = groups[name]
        count = max(len(r["frames"]) for r in rows)
        scores = np.zeros((count, len(rows), 7 if lighting else 5))
        keys = []
        for k, matrix in enumerate(raster.matrices(name, count)):
            key = matrix.tobytes()
            keys.append(key)
            frames = render(key)
            for i, row in enumerate(rows):
                if k < len(row["frames"]):
                    d = row["direction"]
                    ref = reference(bank, row["action_id"], d, k, extra)
                    scores[k, i] = measure(ref, frames[d % 16], shadow=bool(lighting))
        return scores, keys

    def write(name, scores, keys):
        totals[name] = scores.sum((0, 1))
        for k, key in enumerate(keys):
            if key not in cache:
                poses = []
                for d, (rgb, w, h, x, y) in enumerate(render(key)):
                    filename = f"pixel-{len(cache)}-{d}.png"
                    Image.frombytes("RGB", (w, h), rgb).save(
                        images / filename, compress_level=1
                    )
                    poses.append((filename, x, y))
                cache[key] = poses
            for row in groups[name]:
                if k < len(row["frames"]):
                    file, x, y = cache[key][row["direction"] % 16]
                    row["frames"][k].update(
                        file=file,
                        offset_x=profile["center_x"] + x,
                        offset_y=profile["center_y"] + y,
                    )

    for name in groups:
        scores, keys = test(name, base, old_clips)
        reason = verdict.get(name)
        if name not in changed or name == "WaitingHidden":
            reason = "unchanged or concealed"
            if lighting:
                from reconstruct_pair import PREFIXES

                if name in PREFIXES:
                    reason = "paired contact preserved"
        entry = {"surfaceLoss": float(scores[:, :, 0].mean())}
        if not reason:
            trial, other = test(name, actor, new_clips)
            reason = choose(scores, trial)
            entry["trialLoss"] = float(trial[:, :, 0].mean())
            if not reason:
                chosen.add(name)
                scores, keys = trial, other
        entry["reason"] = reason
        report[name] = entry
        write(name, scores, keys)

    # Recheck the actual mix. Reverting one clip can expose a seam with an
    # adjacent clip that passed the all-candidate check.
    trial_clips = list(doc["animations"])
    while True:
        doc["animations"] = [
            new if new["name"] in chosen else old
            for new, old in zip(trial_clips, original["animations"], strict=True)
        ]
        save(target, doc, actor.data)
        veto = pixel_guard.rejected(bank, path, target)
        drop = chosen.intersection(veto)
        if not drop:
            break
        for name in sorted(drop):
            report[name]["reason"] = veto[name]
            write(name, *test(name, base, old_clips))
        chosen -= drop
    render.cache_clear()
    current = sum(v for name, v in totals.items() if name != "WaitingHidden")

    def aggregate(common, union, error):
        return {
            "iou": float(common / union),
            "rgb": float(error / (3 * common)),
            "loss": float((union - common + error / 765) / union),
        }

    prev = aggregate(baseline[0], sum(baseline[:3]), baseline[5])
    final = aggregate(*current[2:5])
    if lighting:
        prev["shadow"] = float(baseline[6] / max(1, baseline[7]))
        final["shadow"] = float(current[5] / max(1, current[6]))
    keep = (
        final["loss"] < prev["loss"]
        and final["iou"] >= prev["iou"]
        and final["rgb"] <= prev["rgb"]
        and (not lighting or final["shadow"] <= prev["shadow"])
    )
    details = {
        "before": prev,
        "candidate": final,
        "accepted": keep,
        "clips": report,
        "kept": len(chosen) if keep else 0,
    }
    if not keep:
        chosen.clear()
        shutil.copyfile(prior / "models" / path.name, target)
        shutil.copyfile(
            prior / "after" / (bank + ".csv"), root / "after" / (bank + ".csv")
        )
        shutil.copyfile(
            prior / "incremental" / (bank + ".zip"),
            root / "incremental" / (bank + ".zip"),
        )
        shutil.copyfile(
            prior / "patch" / folder / "manifest.json", patch / "manifest.json"
        )
    else:
        (patch / "manifest.json").write_text(json.dumps(manifest))
        frame_audit.measure(
            bank, patch, Path("CastViewer"), root / "after" / (bank + ".csv")
        )
        pack(bank, prior, work, None)
        (work / "incremental" / (bank + ".zip")).replace(
            root / "incremental" / (bank + ".zip")
        )
    (root / "patch" / folder).mkdir(exist_ok=True)
    (patch / "manifest.json").replace(root / "patch" / folder / "manifest.json")
    after = group(root / "after" / (bank + ".csv"))
    with (root / "decisions" / (bank + ".csv")).open("w", newline="") as stream:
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
                "motion",
            ]
        )
        for name, rows in after.items():
            if [r[:4] for r in before[name]] != [r[:4] for r in rows]:
                raise ValueError(f"{bank}/{name}: timing mismatch")
            pairs = zip(metrics(before[name]), metrics(rows), strict=True)
            writer.writerow(
                [
                    name,
                    int(keep),
                    len({r[2] for r in rows}),
                    *(v for pair in pairs for v in pair),
                    int(name in chosen),
                ]
            )
    if keep:
        (root / ("changed-" + bank + ".csv")).touch()
    (root / ("complete-" + bank)).touch()
    return details
