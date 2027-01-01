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


def tip_support(distance, slope, weight, tip):
    # End-on views have a wider uncertainty interval on the shaft.
    return weight * np.maximum(0, 1 - ((distance - tip) * slope / 1.28) ** 2) ** 2


def consensus(samples):
    """Estimate a tip along the shaft from views with a common visible end."""
    if len(samples) < 3:
        return None
    distance, slope, weight = np.asarray(samples).T

    votes = tip_support(distance, slope, weight, distance[:, None])
    tip = distance[votes.sum(axis=1).argmax()]
    for _ in range(5):
        w = tip_support(distance, slope, weight, tip)
        if np.count_nonzero(w) < 3:
            return None
        tip = w @ distance / w.sum()
    return tip


def endpoint_samples(views, center, axis):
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
    return samples


def supported_end(views, center, axis):
    """Keep the support for a consensus, including the width of its silhouette."""
    samples = endpoint_samples(views, center, axis)
    tip = consensus(samples)
    if tip is None:
        return None, 0.0
    distance, slope, weight = np.asarray(samples).T
    return tip, tip_support(distance, slope, weight, tip).sum()


def endpoint(views, center, axis):
    return supported_end(views, center, axis)[0]


def ends(views, estimate):
    center, axis, _ = estimate
    return tuple(supported_end(views, center, sign * axis) for sign in (-1, 1))


def hidden(a, b, length):
    """Is the second end unsupported or displaced by a wide silhouette?"""
    tip, strength = a
    other, weight = b
    if tip is None or strength < 3 or weight > min(1.5, 0.3 * strength):
        return False
    return other is None or abs(other + tip - length) > 0.1 * length


def exposed(row, length):
    """Return one observed tip and its outward axis when the other end is hidden."""
    views = pixel_centers(row)
    estimate = shaft(views, length, projection=PROJECTION, prefer_span=True)
    if estimate is None:
        return None
    center, axis, _ = estimate
    measurements = ends(views, estimate)
    for j, end in enumerate(measurements):
        if hidden(end, measurements[1 - j], length):
            outward = (2 * j - 1) * axis
            return center + end[0] * outward, outward
    return None


def pixel_centers(row):
    """Anchor a ray at each pixel center, including for negative sheet offsets."""
    if len(row) != 16:
        raise ValueError("Expected sixteen facings")
    return [(np.array([x + 0.5, y + 0.5]), rgb, mask) for rgb, mask, x, y in row]


def line(row, length):
    views = pixel_centers(row)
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
    a, b = ends(views, estimate)
    left, right = a[0], b[0]
    if left is None or right is None or not 0.65 * length < left + right < 1.3 * length:
        return None
    # A distant boot can follow the same projected line in many facings.
    # A wide silhouette that displaces just one tip cannot establish a span.
    if hidden(a, b, length) or hidden(b, a, length):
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


def visible_error(a, b, original, render, length):
    """Compare the same visible endpoint, leaving unmeasured spans unknown."""
    if a is not None and b is not None:
        raise ValueError("Both endpoints are available, use errors()")
    first = exposed(original, length) if a is None else None
    second = exposed(render, length) if b is None else None
    if (a is None and first is None) or (b is None and second is None):
        return None

    def toward(fit, outward):
        center, axis, span = fit
        if outward @ axis < 0:
            axis = -axis
        return center + 0.5 * span * axis, axis

    if a is not None:
        first = toward(a, second[1])
    if b is not None:
        second = toward(b, first[1])
    dot = first[1] @ second[1]
    if dot <= 0:
        return None
    return np.degrees(np.arccos(min(1, dot))), np.linalg.norm(first[0] - second[0])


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
            "only_visible_tip_error",
            "review",
        )
    )
    readings = []
    singles = []
    for (action, k), original, render in zip(keys, rows, rows, strict=True):
        a, b = line(original, length), line(render, length)
        if a is None or b is None:
            single = visible_error(a, b, original, render, length)
            if single is not None:
                angle, distance = single
                singles.append(distance)
                out.writerow(
                    (
                        action,
                        k,
                        "" if a is None else round(a[2], 5),
                        "" if b is None else round(b[2], 5),
                        "",
                        round(angle, 5),
                        "",
                        "",
                        round(distance, 5),
                        "One tip obscured",
                    )
                )
                continue
            reason = "No reliable line in " + (
                "both" if a is b else "sprite" if a is None else "render"
            )
            out.writerow((action, k, *([""] * 7), reason))
            continue
        row = errors(a, b)
        readings.append(row)
        out.writerow((action, k, *row.round(5), "", ""))
    print(f"Traced {len(readings)} of {len(keys)} poses", file=sys.stderr)
    if readings:
        values = np.asarray(readings)
        print(
            f"Median span {np.median(values[:, 0]):.3f} original, {np.median(values[:, 1]):.3f} rendered",
            file=sys.stderr,
        )
    if singles:
        print(f"One visible tip in {len(singles)} additional poses", file=sys.stderr)
    if readings or singles:
        tip = np.r_[np.asarray(readings).reshape(-1, 6)[:, -2:].ravel(), singles]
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
