"""Triangulate the leather scabbard tip in sixteen upright soldier sprites."""

import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np
from scipy import ndimage
from scripts.third_person.actors import variant_names

from carryfit import subset
from halberd import prop_scale
from reconstruct_score import _reference
from repair_staff import P, unit
from scale_render import frame_world
from shield_scabbard import DATA, LENGTH


def fields(images):
    if len(images) != 16:
        raise ValueError("Expected sixteen facings")
    lo = np.min([[x, y] for _, _, x, y in images], axis=0) - 4
    hi = np.max([[x + m.shape[1], y + m.shape[0]] for _, m, x, y in images], axis=0) + 4
    maps = np.zeros((4, 16, *(hi - lo)[::-1]), dtype="f")
    for d, (rgb, m, x, y) in enumerate(images):
        r, g, b = rgb.transpose(2, 0, 1).astype("f")
        dark = (
            ((133 - r) / 65).clip(0, 1)
            * ((81 - g) / 47).clip(0, 1)
            * ((69 - b) / 45).clip(0, 1)
        )
        leather = (
            ((r - b - 3) / 32).clip(0, 1)
            * ((r - g) / 14).clip(0, 1)
            * ((70 - b) / 50).clip(0, 1)
            * ((185 - r) / 79).clip(0, 1)
        )
        left, top = np.array([x, y]) - lo
        maps[:, d, top : top + m.shape[0], left : left + m.shape[1]] = np.array(
            [m, dark * m, leather * m, (dark * 0.6 + leather * 0.4) * m]
        )
    if not maps[0].any():
        raise ValueError("No visible upright pose")
    return lo, ndimage.gaussian_filter(maps, (0, 0, 0.47, 0.47))


def tip(images, hip, offset=(9.5, -22.75, -3.0)):
    """Search around an upright belt. No rendered prop positions enter the fit."""
    lo, maps = fields(images)
    center = hip + np.asarray(offset)
    mouth = hip + np.array([5.9, 1, 0])

    def score(points):
        uv = P @ points.T
        step = ((P @ mouth)[:, :, None] - uv) / 24
        nx, ny = step[:, 1], -step[:, 0]
        u, v = (uv - (lo + 0.5)[None, :, None]).transpose(1, 0, 2)
        direction = np.broadcast_to(np.arange(16)[:, None], u.shape)

        def sample(channel, along, across=0.0):
            x = u + along * step[:, 0] + across * nx
            y = v + along * step[:, 1] + across * ny
            return ndimage.map_coordinates(
                maps[channel], (direction, y, x), order=1, prefilter=False
            )

        # Prefer narrow, dark edges that end here. A view occluded by a leg
        # can still support the shaft but contributes no tip contrast.
        lower = sample(0, -1.45)
        stem = sample(0, 0.82)
        shaft = sample(0, 3.8)
        shade = sample(3, 0.8) * 0.74 + sample(1, 0.8) * 0.26
        color = sample(2, 3.2) * 0.49 + sample(3, 3.2) * 0.26 + sample(2, 6.0) * 0.25
        sides = sum(sample(0, t, r) for t in (1.8, 3.9) for r in (2.52, -2.52))
        contrast = np.maximum(0, (stem + shaft) * 0.5 - 0.25 * sides)
        missing = (1 - stem) ** 2 + 0.56 * (1 - shaft) ** 2
        support = (
            stem * (1 - lower) * (0.4 + shade)
            + 0.8 * contrast
            + 0.74 * shade
            + 0.65 * color
            - 1.6 * missing
        )
        return (
            support.sum(0)
            - 0.014 * np.sum((points - center) ** 2, axis=1)
            - 0.12 * (np.linalg.norm(points - mouth, axis=1) - 24) ** 2
        )

    grid = center + np.mgrid[-5:6, -4:6, -11:8].reshape(3, -1).T
    values = score(grid)
    peak = grid[values.argmax()]
    far = np.linalg.norm(grid - peak, axis=1) > 2.7
    margin = values.max() - values[far].max()
    close = peak + np.mgrid[-4:5, -4:5, -4:5].reshape(3, -1).T * 0.235
    fine = score(close)
    q = np.average(close, weights=np.exp((fine - fine.max()) / 0.37), axis=0)
    # From the center of the last brown texel to the pointed metal cap.
    return q + 0.33 * unit(q - [6, 31, 1]) - [0, 0, 0.19], fine.max(), margin


def report(src, bank, actions, offset):
    actor, doc = subset(src, ())
    if bank not in variant_names(doc, src.stem):
        raise ValueError(f"No {bank} uniform in {src}")
    px = prop_scale(actor, bank)
    clips = {c["name"]: c for c in doc["animations"]}
    if not actions:
        if bank != "Soldier A00":
            raise ValueError("Specify upright actions for another uniform")
        actions = list(json.loads(DATA.read_text())["actions"])
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(
        ["action", "frame", "x", "y", "z", "support", "margin", "error", "review"]
    )
    for name in actions:
        clip = clips[name]
        extra = clip["extras"]
        for k in range(len(extra["frames"])):
            w = frame_world(actor, clip, k)
            origin = (
                w[actor.names["SpriteOrigin"], :3, 3]
                if "SpriteOrigin" in actor.names
                else np.zeros(3)
            )
            hip = (w[actor.names["Hips"], :3, 3] - origin) * px
            reads = [_reference(bank, extra["actionId"], d, k) for d in range(16)]
            q, score, margin = tip(reads, hip, offset)
            rigid = w[actor.names["Scabbard"]]
            if np.linalg.norm(rigid[:3, 1]) < 0.1:
                raise ValueError(f"Hidden case at {name} frame {k}")
            toe = (rigid[:3, 3] - origin) * px - LENGTH * rigid[:3, 1]
            error = np.linalg.norm(q - toe)
            review = "inspect" if score < 18 or margin < 3 or error > 1.2 else ""
            out.writerow(
                [
                    name,
                    k,
                    *np.round(q, 3),
                    round(score, 3),
                    round(margin, 3),
                    round(error, 3),
                    review,
                ]
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("actions", nargs="*")
    parser.add_argument("--bank", default="Soldier A00")
    parser.add_argument("--offset", type=float, nargs=3, default=(9.5, -22.75, -3.0))
    report(**vars(parser.parse_args()))
