"""Measure both grips along a staff from the sixteen colored sprite views."""

import argparse
import csv
import sys
from dataclasses import dataclass

import numpy as np
from scipy import ndimage
from scipy.signal import find_peaks

import repair_staff
from pose_contours import cameras

PROJECTION = cameras()[:, :2]
STEP = 0.25


@dataclass(frozen=True)
class Trace:
    center: np.ndarray
    axis: np.ndarray
    span: float
    grips: np.ndarray
    scores: np.ndarray

    @property
    def gap(self):
        return self.grips[1] - self.grips[0]


def glove(rgba, mask, coords):
    r, g, b = rgba[:, :, :3].astype(float).transpose(2, 0, 1)
    skin = (
        (r > 110) & (r > 1.085 * g) & (r < 1.88 * g) & (g > 1.24 * b) & (b > 0.17 * r)
    )
    cloth = (g > 58) & (g > 0.96 * r) & (g > 1.22 * b)
    leather = (r > 58) & (r > 1.13 * g) & (g > 0.99 * b)

    def sample(region):
        return ndimage.map_coordinates((mask & region).astype(float), coords, order=1)

    def sides(values):
        return values[:, [2, 3, 4, 5, 11, 12, 13, 14]].mean(axis=1)

    hand = sample(skin)
    warm = 1.3 * sides(hand) + 0.27 * hand[:, 6:11].mean(axis=1)
    return sides(sample(mask)), warm, sides(sample(leather)), sides(sample(cloth))


def profile(views, center, axis, length):
    """Measure width and warm hand colors beside the wood at quarter-pixel steps."""
    half = int(0.44 * length / STEP)
    samples = np.arange(-half, half + 1) * STEP
    evidence = []
    for camera, (origin, rgba, mask) in zip(PROJECTION, views, strict=True):
        along = camera @ axis
        size = np.linalg.norm(along)
        if size < 0.6:
            # Looking down the staff makes the two hands overlap.
            continue
        normal = np.array([-along[1], along[0]]) / size
        shaft = camera @ center - origin + np.outer(samples, along)
        cross = shaft[:, None] + np.outer(np.linspace(-3.65, 3.65, 17), normal)
        coords = cross[:, :, ::-1].transpose(2, 0, 1)
        evidence.append(glove(rgba, mask, coords))

    if len(evidence) < 5:
        raise ValueError("Too few side views of the staff")
    width, warm, brown, green = np.stack(evidence, axis=1)
    # Discount wide projections seen in just a few views, such as a
    # crossing sleeve. Fingers can be in shadow on the back of a fist.
    support = np.percentile(width, [17, 40], axis=0).mean(0)
    strength = np.percentile(warm, [55, 74], axis=0).mean(0)
    leather = np.percentile(brown, [40, 68], axis=0).mean(0)
    value = 0.76 * strength + 0.47 * support + 0.56 * leather - 0.06 * green.mean(0)
    return samples, ndimage.gaussian_filter1d(value, 0.95 / STEP)


def trace(views, length=74.0):
    """Point the axis toward the more distant hand. The gap is unsigned."""
    views = list(views)
    if len(views) != len(PROJECTION):
        raise ValueError("Expected sixteen facings")
    line = repair_staff.shaft(views, length, projection=PROJECTION)
    if line is None:
        raise ValueError("No reliable shaft")
    center, axis, span = line
    pos, score = profile(views, center, axis, length)
    peaks, _ = find_peaks(score, distance=6 / STEP, prominence=0.11, height=0.46)
    if len(peaks) < 2:
        raise ValueError("No reliable pair of grips")
    ranked = peaks[np.argsort(-score[peaks])]
    # During a hand release the remaining sleeve can leave a weak
    # shoulder on the profile. Require support for both hands.
    if score[ranked[1]] < 0.55 * score[ranked[0]]:
        raise ValueError("Weak second grip, check for a release")
    if len(ranked) > 2 and score[ranked[2]] > score[ranked[1]] * 0.90:
        raise ValueError("Ambiguous grip positions")
    pair = np.sort(ranked[:2])
    if abs(pos[pair[0]]) > abs(pos[pair[1]]):
        pair = pair[::-1]
        axis, pos = -axis, -pos
    return Trace(center, axis, span, pos[pair], score[pair])


def report(bank, actions, length):
    _, catalog = repair_staff.inputs()
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(
        (
            "action",
            "frame",
            "x",
            "y",
            "z",
            "dx",
            "dy",
            "dz",
            "span",
            "near",
            "far",
            "gap",
            "score1",
            "score2",
            "review",
        )
    )
    for action in actions:
        info = catalog[bank]["actions"][action]
        for k in range(info["poses"]):
            frames = list(repair_staff.images(bank, action, k))
            try:
                obs = trace(frames, length)
            except ValueError as exc:
                out.writerow([action, k, *([""] * 12), str(exc)])
                continue
            row = np.r_[obs.center, obs.axis, obs.span, obs.grips, obs.gap, obs.scores]
            out.writerow([action, k, *row.round(5), ""])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bank")
    parser.add_argument("actions", nargs="+")
    parser.add_argument(
        "--length", type=float, default=74.0, help="nominal length in game pixels"
    )
    report(**vars(parser.parse_args()))
