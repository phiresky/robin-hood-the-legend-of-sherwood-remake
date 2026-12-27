"""Audit packaged sprites at their exact game anchors, including cast shadows.

The previous comparison archive supplies the original PNGs. Read both releases
from per-bank ZIPs, so concealment and other packaging overrides are included.
"""

import argparse
import base64
import csv
import json
import os
import re
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from PIL import Image

FIELDS = [
    "common",
    "missing",
    "extra",
    "exact",
    "exact565",
    "abs_rgb",
    "shadow_xor",
    "shadow_union",
    "visible",
]


def decode(raw):
    with Image.open(BytesIO(raw)) as im:
        rgba = np.array(im.convert("RGBA"))
    # Normalize keyed and alpha transparency. Keep the shadow as a separate
    # class because the background determines its displayed color.
    packed = rgba.view("<u4")[..., 0]
    rgba[(packed == 0xFF00FB00) | (rgba[..., 3] == 0)] = 0
    return packed


def compare(a, b, dx, dy):
    """Return additive statistics. Exclude empty background from all counts."""
    if int(dx) != dx or int(dy) != dy:
        raise ValueError("Non-integer sprite displacement")
    dx, dy = int(dx), int(dy)
    x, y = max(0, -dx), max(0, -dy)
    w = max(x + a.shape[1], x + dx + b.shape[1])
    h = max(y + a.shape[0], y + dy + b.shape[0])
    left, right = np.zeros((2, h, w), "<u4")
    left[y : y + a.shape[0], x : x + a.shape[1]] = a
    right[y + dy : y + dy + b.shape[0], x + dx : x + dx + b.shape[1]] = b
    u, v = left == 0xFFFF0000, right == 0xFFFF0000
    fg, model = (left != 0) & ~u, (right != 0) & ~v
    overlap = fg & model
    p, q = left[overlap], right[overlap]
    # Packed little-endian RGBA. Count exact matches both before and after
    # truncation to the display's 5/6/5 color precision.
    delta = p ^ q
    count = np.count_nonzero
    error = (
        p.view("u1").reshape(-1, 4)[:, :3].astype("i2")
        - q.view("u1").reshape(-1, 4)[:, :3]
    )
    return (
        len(p),
        count(fg & ~model),
        count(model & ~fg),
        len(p) - count(delta),
        len(p) - count(delta & 0xF8FCF8),
        int(np.abs(error).sum()),
        count(u ^ v),
        count(u | v),
        count(left | right),
    )


def reader(archive):
    path = archive.namelist()[0]
    if not path.endswith("/manifest.json"):
        raise ValueError(f"Unexpected manifest {path}")
    profile = json.loads(archive.read(path))["profiles"][0]
    prefix = path.removesuffix("manifest.json")

    @lru_cache(maxsize=512)
    def image(name):
        raw = archive.read(prefix + name)
        return raw, decode(raw)

    def get(row, frame):
        raw, pic = image(row["path"] + "/" + frame["file"])
        x, y = [frame["offset_" + t] - profile["center_" + t] for t in "xy"]
        return x, y, raw, pic

    return profile["rows"], get


def comparison_paths(prior):
    """Resolve the base gallery and its successive PNG deltas, oldest first."""
    page = prior / "compare.html"
    paths = []
    if page.is_file():
        # Older pixel galleries stored one URL in their page. New pages store
        # the complete ordered list so subsequent runs need only the last page.
        html = page.read_text()
        match = re.search(r'^const priorPath=(?=["\[])', html, re.MULTILINE)
        if match:
            links, _ = json.JSONDecoder().raw_decode(html, match.end())
            if isinstance(links, str):
                links = [links]
            paths.extend(prior / link for link in links)
    return [*paths, prior / "comparisons"]


def load_layers(paths, bank, key):
    layers = []
    for path in paths:
        file = path / bank.encode().hex() / f"{key}.js"
        callback = "receivePixels(" if layers else "receiveFrames("
        text = file.read_text().strip()
        if not text.startswith(callback) or not text.endswith(")"):
            raise ValueError(
                f"Expected {callback} in {file}. Check the prior gallery index."
            )
        name, number, views, images = json.loads(text[len(callback) : -1])
        if (name, number) != (bank, key):
            raise ValueError(f"Source mismatch {bank}/{key}")
        layers.append((views, images))
    return layers


def resolve(layers, direction, frame):
    """Return original and latest sprite, each with its own image namespace."""
    d = str(direction)
    views, images = layers[0]
    ticks, points = views[d][frame]
    source, current = (points[0], images), (points[2], images)
    stats = None
    for changes, data in layers[1:]:
        entry = changes[d][frame]
        if len(entry) > 2 and entry[2]:
            source = entry[2], data
        current = entry[0][1], data
        stats = entry[1]
    return ticks, source, current, stats


def audit(bank, prior, root, stream):
    writer = csv.writer(stream)
    writer.writerow(
        ["action", "direction", "frame", "ticks"]
        + [t + s for t in ("prior_", "current_") for s in FIELDS]
    )
    folder = bank.encode().hex()
    gallery = root / "comparisons" / folder
    gallery.mkdir(parents=True, exist_ok=True)
    paths = comparison_paths(prior)
    total = 0
    with (
        ZipFile(prior / "incremental" / (bank + ".zip")) as previous,
        ZipFile(root / "incremental" / (bank + ".zip")) as current,
    ):
        old, read_old = reader(previous)
        new, read_new = reader(current)
        groups = {}
        for a, b in zip(old, new, strict=True):
            groups.setdefault(a["action_id"], []).append((a, b))
        extra = {}
        if len(paths) == 1 and any(a["direction"] >= 16 for a in old):
            from roster import source as source_folder

            base = source_folder(bank)
            profile = json.loads((base / "manifest.json").read_bytes())["profiles"][0]
            extra = {
                (r["action_id"], r["direction"]): r
                for r in profile["rows"]
                if r["direction"] >= 16
            }
        for key, pairs in groups.items():
            layers = load_layers(paths, bank, key)
            data, poses, filenames = {}, {}, {}
            for a, b in pairs:
                action, d = a["action"], a["direction"]
                if any(a[k] != b[k] for k in ("action", "direction", "action_id")):
                    raise ValueError(f"Mismatched action {bank}/{action}")
                seq = poses[d] = []
                if any(len(views[str(d)]) != len(a["frames"]) for views, _ in layers):
                    raise ValueError(f"Frame count mismatch {bank}/{action}/{d}")
                for i, (f, g) in enumerate(zip(a["frames"], b["frames"], strict=True)):
                    ticks, (point, images), (old_point, old_images), _ = resolve(
                        layers, d, i
                    )
                    if f["delay"] + 1 != ticks or g["delay"] + 1 != ticks:
                        raise ValueError(f"Timing mismatch {bank}/{action}")
                    x, y, file = point
                    override = None
                    if d >= 16 and extra:
                        # Some earlier galleries indexed off-dial frames by basename.
                        # Each facing owns its own folder and may reuse that basename.
                        ref = extra[key, d]
                        f0 = ref["frames"][i]
                        x, y = [
                            f0["offset_" + axis] - profile["center_" + axis]
                            for axis in "xy"
                        ]
                        file = f"original-{d}-{i}"
                        raw = (base / ref["path"] / f0["file"]).read_bytes()
                        data[file] = base64.b64encode(raw).decode()
                        override = [x, y, file]
                        source = decode(raw)
                    else:
                        source = decode(base64.b64decode(images[file], validate=True))
                    metrics = []
                    refs = []
                    for index, (row, frame, get) in enumerate(
                        ((a, f, read_old), (b, g, read_new))
                    ):
                        u, v, raw, pic = get(row, frame)
                        metrics.extend(map(int, compare(source, pic, u - x, v - y)))
                        if index == 0:
                            if (u, v) == tuple(old_point[:2]) and old_images[
                                old_point[2]
                            ] == base64.b64encode(raw).decode():
                                refs.append(None)
                                continue
                            if len(paths) > 1:
                                raise ValueError(
                                    f"Archived sprite differs from gallery {bank}/{action}/{d}/{i}"
                                )
                        # Basenames may repeat across different facing folders.
                        if raw not in filenames:
                            filename = str(len(filenames))
                            filenames[raw] = filename
                            data[filename] = base64.b64encode(raw).decode()
                        refs.append([u, v, filenames[raw]])
                    seq.append(
                        [refs, metrics, override] if override else [refs, metrics]
                    )
                    writer.writerow([action, d, i, ticks, *metrics])
                    total += 1
            (gallery / f"{key}.js").write_text(
                "receivePixels("
                + json.dumps([bank, key, poses, data], separators=(",", ":"))
                + ")"
            )
    return total


def index(prior, root):
    template = Path(__file__).with_name("compare_passes.html").read_text()
    roster = {}
    for bank, meta in json.loads((root / "roster.json").read_bytes()).items():
        if not (root / "pixels" / (bank + ".csv")).exists():
            continue
        roster[bank] = [
            bank.encode().hex(),
            {a: row["id"] for a, row in meta["actions"].items()},
        ]
    links = [
        Path(os.path.relpath(path, root)).as_posix() + "/"
        for path in comparison_paths(prior)
    ]
    html = template.replace("/*PIXELS*/null", json.dumps(links)).replace(
        "/*ROSTER*/", json.dumps(roster).replace("<", "\\u003c")
    )
    (root / "compare.html").write_text(html)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prior", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("banks", nargs="*")
    args = parser.parse_args()
    if not args.banks:
        index(args.prior, args.root)
    for bank in args.banks:
        dest = args.root / "pixels" / (bank + ".csv")
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(".tmp")
        with tmp.open("w", newline="") as stream:
            count = audit(bank, args.prior, args.root, stream)
        tmp.replace(dest)
        print(bank, count, flush=True)
