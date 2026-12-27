"""Rank contact and silhouette errors against the previous campaign snapshot."""

import argparse
import base64
import csv
import gzip
import json
import os
from collections import defaultdict
from pathlib import Path
from urllib.parse import quote


def read(path):
    with path.open(newline="") as stream:
        yield from csv.DictReader(stream)


def keyed(path, columns):
    index = {}
    for row in read(path):
        key = tuple(row[c] for c in columns)
        if key in index:
            raise ValueError(f"{path}: duplicate {key}")
        index[key] = row
    return index


def pack(values):
    """Compress each metric separately so opening one costs only one decode."""
    data = json.dumps(values, separators=(",", ":"), allow_nan=False).encode()
    return base64.b64encode(gzip.compress(data, compresslevel=2, mtime=0)).decode()


def number(row, field):
    return float(row[field]) if row and row.get(field) else None


def collect(root, prior):
    clips = keyed(root / "temporal.csv", ("bank", "action"))
    old = keyed(prior / "temporal.csv", ("bank", "action"))
    if not clips or clips.keys() != old.keys():
        raise ValueError("Snapshots need matching clip inventories")
    ids = {key: i for i, key in enumerate(clips)}
    details = []
    accepted = set()
    for bank in sorted({b for b, _ in clips}):
        decisions = root / "decisions" / (bank + ".csv")
        if decisions.exists():
            accepted.update(
                (bank, r["action"]) for r in read(decisions) if int(r["accepted"])
            )
    for key, c in clips.items():
        b, a = key
        if c["poses"] != old[key]["poses"]:
            raise ValueError(f"{key}: pose count changed")
        neighbors = [ids[b, c[k]] if c[k] else None for k in ("previous", "following")]
        details.append([b, a, int(c["poses"]), *neighbors, key in accepted])
    result = defaultdict(list)
    worst = {}
    coverage = defaultdict(int)
    # Store every directional overlap. A clip average can hide a single
    # failed view, and its weakest view may change between passes.
    for b in sorted({b for b, _ in clips}):
        path = Path("after") / (b + ".csv")
        baseline = keyed(prior / path, ("action", "frame", "direction"))
        for r in read(root / path):
            a, k, d = r["action"], r["frame"], r["direction"]
            i = ids[b, a]
            prev = baseline.pop((a, k, d))
            if r["ticks"] != prev["ticks"]:
                raise ValueError(f"{b}/{a}: timing changed")
            k, d = int(k), int(d)
            if not 0 <= k < details[i][2] or d < 0:
                raise ValueError(f"{b}/{a}: invalid frame {k} or direction {d}")
            score = float(r["iou"])
            previous = float(prev["iou"])
            if not 0 <= score <= 1 or not 0 <= previous <= 1:
                raise ValueError(f"{b}/{a}: invalid overlap")
            result["shape"].append([i, k, d, "", score, previous])
            coverage[i, k] |= 1 << d
            if (i, k) not in worst or score < worst[i, k][0]:
                worst[i, k] = score, d
        if baseline:
            raise ValueError(f"{b}: missing directional frames")
    if len(coverage) != sum(r[2] for r in details):
        raise ValueError("Silhouette audit is missing poses")
    for key, r in clips.items():
        i = ids[key]
        for metric, field, label, frame in (
            ("turn", "max_deg", "joint", r["frame"]),
            ("foot", "drift_px", "foot", r["drift_frame"]),
            ("entry", "entry_relative_px", "entry_relative_marker", 0),
            ("exit", "exit_relative_px", "exit_relative_marker", details[i][2] - 1),
            ("loop", "loop_relative_px", "loop_relative_marker", details[i][2] - 1),
        ):
            value = number(r, field)
            if value is not None:
                k = int(frame)
                result[metric].append(
                    [i, k, worst[i, k][1], r[label], value, number(old[key], field)]
                )
    columns = ("bank", "action", "frame", "weapon")
    prev_weapons = keyed(prior / "weapons.csv", columns)
    seen = set()
    for r in read(root / "weapons.csv"):
        key = tuple(r[c] for c in columns)
        b, a, index, part = key
        i, k = ids[b, a], int(index)
        if coverage[i, k] != (1 << int(r["directions"])) - 1:
            raise ValueError(f"{key}: incomplete facing coverage")
        seen.add((i, k))
        previous = prev_weapons.get(key)
        for metric, field, column in (
            ("weapon", "worst_gap_px", "direction"),
            ("angle", "worst_angle_deg", "angle_direction"),
            ("hand", "grip_gap_px", None),
        ):
            value = number(r, field)
            if value is None:
                continue
            was = number(previous, field)
            label = part
            if column:
                direction = int(r[column])
                if not 0 <= direction < int(r["directions"]):
                    raise ValueError(f"{key}: bad {column}")
                if r["attachment"] == "possible_stow":
                    label += " · stowed?"
            else:
                eligible = ("hand", "check_gap")
                if r["attachment"] not in eligible:
                    continue
                if previous and previous["attachment"] not in eligible:
                    was = None
                label += " · " + r["hand"]
                direction = worst[i, k][1]
            result[metric].append([i, k, direction, label, value, was])
    if seen != coverage.keys():
        raise ValueError("Weapon audit is missing poses")
    return details, result


def build(root, prior, output):
    if not (root / "compare.html").is_file():
        raise FileNotFoundError(root / "compare.html")
    details, result = collect(root, prior)
    data = {
        "viewer": quote(os.path.relpath(root / "compare.html", output.parent)),
        "current": root.name,
        "prior": prior.name,
        "clips": details,
        "observations": {k: pack(v) for k, v in result.items()},
    }
    template = Path(__file__).with_suffix(".html").read_text()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        template.replace(
            "/*DATA*/", json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")
        )
    )
    print(output, len(details), "clips", {k: len(v) for k, v in result.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--prior", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    build(args.root, args.prior, args.output or args.root / "contact.html")
