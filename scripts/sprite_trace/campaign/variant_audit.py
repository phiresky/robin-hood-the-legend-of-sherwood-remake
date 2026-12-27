"""Measure reuse candidates across numbered soldier banks at native anchors."""

import argparse
import base64
import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from fidelity import embedded_frames
from reconstruct_pixels import decode
from roster import config, source


def frames(name, viewer):
    root = source(name)
    profile = json.loads((root / "manifest.json").read_bytes())["profiles"][0]
    last = None
    for row in profile["rows"]:
        d, key = row["direction"], row["action_id"]
        if viewer and d < 16 and key != last:
            images = embedded_frames(viewer, name, key)
            last = key
        for k, f in enumerate(row["frames"]):
            x, y = (
                f["offset_x"] - profile["center_x"],
                f["offset_y"] - profile["center_y"],
            )
            if viewer and d < 16:
                u, v, data = images[d][k]
                if (x, y) != (u, v):
                    raise ValueError(f"{name}: mismatch at {key}/{d}/{k}")
                raw = base64.b64decode(data, validate=True)
            else:
                raw = (root / row["path"] / f["file"]).read_bytes()
            yield (
                (row["action"], key, d, k),
                (f["delay"], f["distance"], row["action_done"]),
                (int(x), int(y)),
                decode(raw),
            )


def align(a, b, x, y):
    if (x, y) == (0, 0) and a.shape == b.shape:
        return a, b
    u, v = max(0, -x), max(0, -y)
    h = max(v + a.shape[0], v + y + b.shape[0])
    w = max(u + a.shape[1], u + x + b.shape[1])
    left, right = np.zeros((2, h, w), dtype=a.dtype)
    left[v : v + a.shape[0], u : u + a.shape[1]] = a
    right[v + y : v + y + b.shape[0], u + x : u + x + b.shape[1]] = b
    return left, right


def measure(a, b):
    m = (a != 0) & (a != 0xFFFF0000)
    n = (b != 0) & (b != 0xFFFF0000)
    count = np.count_nonzero
    delta = count(m ^ n)
    shadow = count((a == 0xFFFF0000) ^ (b == 0xFFFF0000))
    same = m & n
    diff = np.abs(
        a[same].view("u1").reshape(-1, 4)[:, :3].astype("i2")
        - b[same].view("u1").reshape(-1, 4)[:, :3]
    )
    return {
        "mask_frames": int(delta > 0),
        "mask_pixels": delta,
        "union": count(m | n),
        "shadow_frames": int(shadow > 0),
        "shadow_pixels": shadow,
        "shared": count(same),
        "rgb_abs": int(diff.sum()),
        "strong_color_pixels": count(diff.sum(1) >= 96),
    }


def audit(group, viewer):
    master, *variants = group
    streams = [frames(name, viewer) for name in group]
    totals = [Counter() for _ in variants]
    for first, *others in zip(*streams, strict=True):
        ident, meta, (x, y), a = first
        for bname, total, (idx, info, (u, v), b) in zip(
            variants, totals, others, strict=True
        ):
            if ident != idx:
                raise ValueError((master, ident, bname, idx))
            total.update(
                frames=1,
                timing_frames=int(meta != info),
                shifted_frames=int((x, y) != (u, v)),
            )
            total.update(measure(*align(a, b, u - x, v - y)))
    for name, row in zip(variants, totals, strict=True):
        yield dict(
            master=master,
            variant=name,
            **row,
            overlap=1 - row["mask_pixels"] / row["union"],
            mae=row["rgb_abs"] / max(1, 3 * row["shared"]),
        )


def families():
    groups = defaultdict(set)
    for profile in config["soldiers"].values():
        bank = profile["filename"]
        groups[re.sub(r"\d\d$", "", bank)].add(bank)
    return {k: sorted(v) for k, v in groups.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--viewer", type=Path)
    parser.add_argument("--family", action="append")
    args = parser.parse_args()
    with args.out.open("w", newline="") as stream:
        writer = None
        for family, banks in sorted(families().items()):
            if len(banks) < 2 or (args.family and family not in args.family):
                continue
            for record in audit(banks, args.viewer):
                if writer is None:
                    writer = csv.DictWriter(stream, fieldnames=record)
                    writer.writeheader()
                writer.writerow(record)
                stream.flush()
