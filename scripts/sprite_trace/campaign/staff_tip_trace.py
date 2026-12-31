"""Triangulate the visible staff tips separately in the sprites and GLB renders."""

import argparse
import csv
import sys
from pathlib import Path

import numpy as np
from scripts.third_person.actors import VARIANTS, variant_names

from carryfit import subset
from repair_staff import shaft
from scale_render import default_name, frame_world, select_materials, sprite_rows
from staff_grip_trace import PROJECTION


def line(row, length):
    """Anchor a ray at each pixel center, including for negative sheet offsets."""
    if len(row) != 16:
        raise ValueError("Expected sixteen facings")
    views = [(np.array([x + 0.5, y + 0.5]), rgb, mask) for rgb, mask, x, y in row]
    return shaft(views, length, projection=PROJECTION)


def errors(reference, rendered):
    """Match the two unsigned lines and compare their measured endpoints."""
    center, axis, length = reference
    pos, direction, span = rendered
    if axis @ direction < 0:
        direction = -direction
    angle = np.degrees(np.arccos(np.clip(axis @ direction, -1.0, 1.0)))
    shift = pos - center
    half = (direction * span - axis * length) / 2
    tips = np.linalg.norm([shift - half, shift + half], axis=1)
    return np.r_[length, span, np.linalg.norm(shift), angle, np.sort(tips)]


def report(model, actions, length, bank, colors, profiles):
    if not np.isfinite(length) or length <= 0:
        raise ValueError("Expected a positive staff search length")
    actor, doc = subset(model, ())
    name = bank or model.stem
    if VARIANTS in doc.get("extensions", {}):
        names = variant_names(doc, model.stem)
        name = bank or default_name(doc, names)
        if name not in names:
            raise ValueError(f"Select a uniform with --bank from {names}")
        select_materials(actor, doc, names.index(name))
    clips = {c["name"]: c for c in doc["animations"]}
    keys = [(s, k) for s in actions for k in range(len(clips[s]["extras"]["frames"]))]
    poses = (
        (clips[s]["extras"]["actionId"], k, frame_world(actor, clips[s], k))
        for s, k in keys
    )
    rows = sprite_rows(actor, name, poses, colors, profiles)
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(
        (
            "action",
            "frame",
            "sprite_span",
            "render_span",
            "center_error",
            "degrees",
            "closer_tip_error",
            "farther_tip_error",
            "review",
        )
    )
    readings = []
    for (action, k), original, render in zip(keys, rows, rows, strict=True):
        a, b = line(original, length), line(render, length)
        if a is None or b is None:
            reason = "No reliable line in " + (
                "both" if a is b else "sprite" if a is None else "render"
            )
            out.writerow((action, k, *([""] * 6), reason))
            continue
        row = errors(a, b)
        readings.append(row)
        out.writerow((action, k, *row.round(5), ""))
    print(f"Traced {len(readings)} of {len(keys)} poses", file=sys.stderr)
    if readings:
        values = np.asarray(readings)
        print(
            f"Median span {np.median(values[:, 0]):.3f} original, {np.median(values[:, 1]):.3f} rendered",
            file=sys.stderr,
        )
        tip = values[:, -2:]
        print(
            f"Tip error in pixels, median {np.median(tip):.3f}, 90th percentile {np.percentile(tip, 90):.3f}, max {tip.max():.3f}",
            file=sys.stderr,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("actions", nargs="+")
    parser.add_argument(
        "--length",
        type=float,
        default=74.0,
        help="Nominal search length in game pixels",
    )
    parser.add_argument(
        "--bank", help="Sprite bank or material variant, defaults to the filename stem"
    )
    parser.add_argument("--colors", type=Path, default=Path("../inverse"))
    parser.add_argument("--profiles", type=Path, default=Path("../phase2"))
    report(**vars(parser.parse_args()))
