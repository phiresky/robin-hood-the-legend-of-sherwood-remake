"""Measure silhouette overlap against native sprite frames in game coordinates."""

import argparse
import base64
import csv
import io
import json
import math
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image


@lru_cache(maxsize=3)
def embedded_frames(root, name, key):
    """Read the exact PNGs embedded by cast_viewer, without executing JavaScript."""
    script = (root / name.encode().hex() / f"{key}.js").read_text()
    bank, action_id, frames = json.loads(
        "[" + script.removeprefix("sprites(").removesuffix(")") + "]"
    )
    if (bank, action_id) != (name, key):
        raise ValueError("Mismatched viewer frames")
    return frames


def load(path):
    if isinstance(path, tuple):
        root, name, key, d, k, dx, dy = path
        x, y, encoded = embedded_frames(root, name, key)[d][k]
        if (dx, dy) != (x, y):
            raise ValueError(f"{name}: mismatched viewer offsets")
        path = io.BytesIO(base64.b64decode(encoded, validate=True))
    with Image.open(path) as im:
        rgba = np.array(im.convert("RGBA"))
    # RGB green keys the background. Pure blue stores cast shadows.
    color = rgba.view("<u4").reshape(rgba.shape[:2])
    mask = (color != 0xFF00FB00) & (color != 0xFFFF0000) & (rgba[:, :, 3] > 0)
    return rgba, mask


@lru_cache(maxsize=256)
def silhouette(path):
    mask = load(path)[1]
    y, x = np.nonzero(mask)
    return mask, len(x), (float(x.mean()), float(y.mean())) if len(x) else (0.0, 0.0)


def overlap(a, b, dx, dy):
    """Count common foreground pixels with b placed at (dx,dy) relative to a."""
    y, x = max(0, dy), max(0, dx)
    h = min(a.shape[0], dy + b.shape[0]) - y
    w = min(a.shape[1], dx + b.shape[1]) - x
    if w <= 0 or h <= 0:
        return 0
    return int(
        np.count_nonzero(
            a[y : y + h, x : x + w] & b[y - dy : y - dy + h, x - dx : x - dx + w]
        )
    )


def compare(old, new, dx, dy):
    a, sa, (ax, ay) = silhouette(old)
    b, sb, (bx, by) = silhouette(new)

    def score(x, y):
        shared = overlap(a, b, x, y)
        return shared / (sa + sb - shared) if sa + sb else 1.0

    raw = score(dx, dy)
    centered = score(round(ax - bx), round(ay - by))
    return (
        raw,
        centered,
        math.hypot(ax - bx - dx, ay - by - dy) if sa and sb else None,
        sa,
        sb,
    )


def preview(old, new, dx, dy, path):
    a, am = load(old)
    b, bm = load(new)
    x = max(0, -dx)
    y = max(0, -dy)
    w = max(a.shape[1], dx + b.shape[1]) + x
    h = max(a.shape[0], dy + b.shape[0]) + y
    image = np.full((h, 3 * w, 3), [37, 48, 54], dtype="u1")
    bits = np.zeros((h, w), dtype="u1")
    for i, (p, m, u, v) in enumerate([(a, am, x, y), (b, bm, x + dx, y + dy)]):
        bits[v : v + p.shape[0], u : u + p.shape[1]] += m.astype("u1") * (i + 1)
        image[v : v + p.shape[0], u + w * i : u + w * i + p.shape[1]][m] = p[:, :, :3][
            m
        ]
    image[:, w * 2 :] = np.array(
        [[37, 48, 54], [66, 196, 217], [255, 146, 69], [242, 241, 222]], dtype="u1"
    )[bits]
    Image.fromarray(image).save(path, compress_level=1)


def measure(job, reuse=None):
    name, original, rendered, out, stamp = job
    out.mkdir(exist_ok=True, parents=True)

    def profile(root):
        return json.loads((root / "manifest.json").read_bytes())["profiles"][0]

    a, b = profile(original), profile(rendered)
    sprites = Path(stamp[2][0]) if len(stamp) > 2 else None
    groups = {}
    reused = {}
    if reuse:
        previous, destination = reuse
        old = profile(previous)
        prior = json.loads((destination / "data.json").read_bytes())
        if prior["stamp"][:2] != [
            stamp[0],
            [
                str((previous / "manifest.json").resolve()),
                (previous / "manifest.json").stat().st_mtime_ns,
            ],
        ]:
            raise ValueError(f"{name}: stale base report")
        if (old["center_x"], old["center_y"]) != (b["center_x"], b["center_y"]):
            raise ValueError(f"{name}: changed anchor")
        changed = {
            right["action"]
            for left, right in zip(old["rows"], b["rows"], strict=True)
            if left != right
        }
        for row in prior["rows"]:
            if row["action"] not in changed:
                reused[row["action"]] = row
                src = destination / Path(row["image"]).name
                (out / src.name).write_bytes(src.read_bytes())
    for left, right in zip(a["rows"], b["rows"], strict=True):
        if any(
            left[k] != right[k]
            for k in ("direction", "action", "action_id", "action_done")
        ):
            raise ValueError(f"{name}: mismatched rows")
        if left["action"] in reused:
            continue
        rows = groups.setdefault(left["action"], [])
        for k, (f, g) in enumerate(zip(left["frames"], right["frames"], strict=True)):
            if any(f[t] != g[t] for t in ("delay", "distance", "sound_id")):
                raise ValueError(f"{name}: clip metadata mismatch")
            offsets = [
                round(
                    (g["offset_" + t] - b["center_" + t])
                    - (f["offset_" + t] - a["center_" + t])
                )
                for t in ("x", "y")
            ]
            origin = original / left["path"] / f["file"]
            if sprites and left["direction"] < 16:
                origin = (
                    sprites,
                    name,
                    left["action_id"],
                    left["direction"],
                    k,
                    f["offset_x"] - a["center_x"],
                    f["offset_y"] - a["center_y"],
                )
            args = (
                origin,
                rendered / right["path"] / g["file"],
                *offsets,
            )
            rows.append((*compare(*args), f["delay"] + 1, left["direction"], k, args))
    stats = list(reused.values())
    for action, rows in groups.items():
        worst = min(rows, key=lambda r: r[0])
        if not action.isalnum():
            raise ValueError(f"{name}: invalid action {action!r}")
        picture = out / (action + ".png")
        preview(*worst[-1], picture)
        ticks = sum(r[5] for r in rows)

        def mean(j, rows=rows):
            weight = sum(r[5] for r in rows if r[j] is not None)
            return (
                round(sum(r[5] * r[j] for r in rows if r[j] is not None) / weight, 5)
                if weight
                else None
            )

        stats.append(
            {
                "bank": name,
                "action": action,
                "entries": len(rows),
                "ticks": ticks,
                "iou": mean(0),
                "centered": mean(1),
                "drift_px": mean(2),
                "source_area": mean(3),
                "render_area": mean(4),
                "minimum": round(worst[0], 5),
                "direction": worst[6],
                "frame": worst[7],
                "empty_source": sum(not r[3] for r in rows),
                "empty_render": sum(not r[4] for r in rows),
                "image": picture.relative_to(out.parent.parent).as_posix(),
            }
        )
    cache = out / "data.json"
    tmp = cache.with_suffix(".tmp")
    tmp.write_text(json.dumps({"stamp": stamp, "rows": stats}))
    tmp.replace(cache)
    silhouette.cache_clear()
    return stats


def worker(job):
    name, original, rendered, out, stamp, reuse = job
    subprocess.run(
        [
            sys.executable,
            __file__,
            "--measure",
            name,
            str(original),
            str(rendered),
            str(out),
            json.dumps(stamp),
            json.dumps(reuse),
        ],
        check=True,
    )
    return json.loads((out / "data.json").read_bytes())["rows"]


def audit(args):
    from roster import banks, source

    pending = []
    allrows = []
    missing = []
    for name in sorted(banks):
        original = source(name)
        rendered = args.banks / f"Cast {name}.rhs.d"
        if not rendered.exists() and name.lower() == "sherif":
            rendered = (
                args.banks / f"Cast {'Sherif' if name == 'sherif' else 'sherif'}.rhs.d"
            )
        if not (rendered / "manifest.json").is_file():
            missing.append(name)
            continue
        reuse = None
        if args.reuse:
            patch, base_report = args.reuse
            dst = patch / rendered.name
            old = base_report / "images" / name
            if (old / "data.json").is_file() and not args.force:
                reuse = [str(rendered), str(old)]
            if (dst / "manifest.json").is_file():
                rendered = dst
        output = args.output / "images" / name
        stamp = [
            [str(p.resolve()), p.stat().st_mtime_ns]
            for p in (original / "manifest.json", rendered / "manifest.json")
        ]
        if args.viewer:
            stamp.append([str((args.viewer / "assets").resolve()), 0])
        cache = output / "data.json"
        if cache.exists() and not args.force:
            current = json.loads(cache.read_bytes())
            if current["stamp"][:2] == stamp[:2] and all(
                (args.output / r["image"]).exists() for r in current["rows"]
            ):
                allrows.extend(current["rows"])
                continue
        pending.append((name, original, rendered, output, stamp, reuse))
    print(len(pending), "banks to process, missing", len(missing), flush=True)
    with ThreadPoolExecutor(args.jobs) as pool:
        for rows in pool.map(worker, pending):
            allrows.extend(rows)
            print(
                rows[0]["bank"], len(rows), sum(r["entries"] for r in rows), flush=True
            )
    return report(allrows, missing, args)


def report(allrows, missing, args):
    allrows.sort(key=lambda r: r["iou"])
    total = sum(r["entries"] for r in allrows)
    if not allrows:
        raise ValueError("No baked banks")
    with (args.output / "fidelity.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=allrows[0].keys())
        writer.writeheader()
        writer.writerows(allrows)
    template = Path(__file__).with_suffix(".html").read_text()
    report = template.replace(
        "/*REPORT_DATA*/",
        json.dumps(allrows, separators=(",", ":")).replace("<", r"\u003c"),
    )
    (args.output / "index.html").write_text(report)
    print(len(allrows), "clips", total, "entries")
    if args.require_all and (missing or len(allrows) != 9161 or total != 906608):
        raise ValueError(f"Incomplete campaign: {missing}")
    return allrows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--banks", type=Path, default=Path("sharp"))
    parser.add_argument("--output", type=Path, default=Path("mount/audit"))
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--require-all", action="store_true")
    parser.add_argument(
        "--viewer",
        type=Path,
        help="Reuse embedded source PNGs from this matching offline viewer",
    )
    parser.add_argument("--force", action="store_true")
    parser.add_argument(
        "--reuse",
        nargs=2,
        type=Path,
        metavar=("PATCH", "BASE_REPORT"),
        help="Use patched banks where present. Trust prior scores for unchanged manifest rows backed by identical PNGs.",
    )
    parser.add_argument("--measure", nargs="+", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.measure:
        name, original, rendered, out, stamp, *extra = args.measure
        reuse = json.loads(extra[0]) if extra else None
        measure(
            (name, Path(original), Path(rendered), Path(out), json.loads(stamp)),
            tuple(map(Path, reuse)) if reuse else None,
        )
        sys.exit()
    if args.reuse and args.reuse[1].resolve() == args.output.resolve():
        parser.error("Use a separate output directory for the patched report")
    audit(args)
