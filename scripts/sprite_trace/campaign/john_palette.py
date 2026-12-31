"""Light Little John's leather, hose and staff in native sprite renders."""

import argparse
from pathlib import Path

import numpy as np

from forest_palette import paint, samples

EQUIPMENT = {"Staff": (1.035, 1.15, 1.40)}


def palette(names, xyz, rgb):
    """Keep the original head and neck. Separate leather from cloth by albedo."""
    y, z = xyz[:, 1:].T
    red, green, _ = rgb.T
    olive = red < 1.225 * green
    parts = np.array(
        [name.removeprefix("Left").removeprefix("Right") for name in names]
    )
    gain = np.ones_like(xyz, dtype=float)

    hand = (parts == "Hand") | np.char.startswith(parts, "Curl")
    gain[hand] = (1.02, 1.18, 1.175)
    arm = np.isin(parts, ("Arm", "ForeArm"))
    gain[arm] = (0.96, 1.12, 0.80)
    cape = np.isin(parts, ("Shoulder", "Spine", "Spine01")) | (arm & (y > 49))
    gain[cape] = (0.69, 0.61, 0.53)
    gain[(arm | cape) & olive] = (0.92, 1.18, 0.74)

    # The upper legs also drive part of the hem. Interpolate through the
    # cloth from back to front so a side view never shows a sharp seam.
    waist = np.isin(parts, ("Hips", "UpLeg", "Spine02"))
    gain[waist] = (0.87, 0.94, 0.71)
    tunic = waist & olive & (y >= 27)
    front = np.clip(0.5 + z[tunic, None] / 7, 0, 1)
    gain[tunic] = (1 - front) * (0.985, 1.015, 0.95) + front * (1.13, 1.24, 1.02)

    boot = np.isin(parts, ("Leg", "Foot", "ToeBase"))
    cuff = np.clip((y[boot, None] - 11) / 6, 0, 1)
    gain[boot] = (1 - cuff) * (1.135, 0.99, 0.53) + cuff * (1.015, 0.925, 0.54)
    gain[olive & ((boot & (y > 9)) | (waist & (y < 27)))] = (0.955, 1.315, 0.73)
    return gain


def costume(actor):
    if actor.v.shape != (34426, 3) or "RightCurlThumb2" not in actor.names:
        raise ValueError("Expected the articulated Little John model")
    return palette(*samples(actor, "LittleJohn"))


def build(src, dst):
    paint(src, dst, costume, EQUIPMENT)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
