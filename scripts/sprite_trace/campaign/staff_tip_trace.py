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


def consensus(samples):
    """Estimate a tip along the shaft from views with a common visible end."""
    if len(samples) < 3:
        return None
    distance, slope, weight = np.asarray(samples).T

    # Compare distances in screen pixels. Almost end-on measurements have
    # a wider uncertainty interval on the shaft than side views.
    def support(delta):
        return weight * np.maximum(0, 1 - (delta * slope / 1.28) ** 2) ** 2

    votes = support(distance[:, None] - distance)
    tip = distance[votes.sum(axis=1).argmax()]
    for _ in range(5):
        w = support(distance - tip)
        if np.count_nonzero(w) < 3:
            return None
        tip = w @ distance / w.sum()
    return tip


def endpoint(views, center, axis):
    samples = []
    for camera, (origin, _, mask) in zip(PROJECTION, views, strict=True):
        ray = camera @ axis
        slope = np.linalg.norm(ray)
        if slope < 0.61:
            continue
        along = ray / slope
        normal = np.array([along[1], -along[0]])
        points = np.argwhere(mask)[:, ::-1] + origin - camera @ center
        height = np.abs(points @ normal)
        t = points @ along
        strip = t[height <= 1.2]
        if len(strip) < 9:
            continue
        end = strip.max()
        edge = t - end
        # A boot, sleeve or bow can extend past the shaft in silhouette.
        # Prefer narrow ends with a continuous visible run behind them.
        behind = -edge[(edge >= -5) & (height < 1.2) & (edge <= 0)]
        gap = np.diff(np.sort(np.r_[behind, 5.0])).max(initial=0)
        wide = np.count_nonzero(
            (np.abs(edge + 1.5) <= 2.65) & (height < 3.51) & (height > 1.8)
        )
        ahead = np.count_nonzero((edge > 0.1) & (edge < 2) & (height < 2.1))
        cost = 1 + 0.44 * wide + 0.6 * ahead + 3 * max(0, gap - 1.55) ** 2
        samples.append((end / slope, slope, slope**2 / cost))
    return consensus(samples)


def line(row, length):
    """Anchor a ray at each pixel center, including for negative sheet offsets."""
    if len(row) != 16:
        raise ValueError("Expected sixteen facings")
    views = [(np.array([x + 0.5, y + 0.5]), rgb, mask) for rgb, mask, x, y in row]
    result = measured_ends(views, shaft(views, length, projection=PROJECTION), length)
    if result is not None and result[2] >= 0.8 * length:
        return result
    # A shorter weapon can also triangulate. Only replace a measured span
    # if both ends of a longer shaft independently agree across views.
    retry = shaft(views, length, projection=PROJECTION, prefer_span=True)
    longer = measured_ends(views, retry, length)
    if longer is not None and 0.8 * length <= longer[2] <= 1.15 * length:
        return longer
    return result


def measured_ends(views, estimate, length):
    """Apply the same two independent endpoint checks to either line fit."""
    if estimate is None:
        return None
    center, axis, _ = estimate
    left = endpoint(views, center, -axis)
    right = endpoint(views, center, axis)
    if left is None or right is None or not 0.65 * length < left + right < 1.3 * length:
        return None
    return center + (right - left) * 0.5 * axis, axis, left + right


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
