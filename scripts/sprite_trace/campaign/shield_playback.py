"""Preserve independent sword and shield contacts between native keys."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation

from carryfit import subset
from halberd_hands import prop_scale
from repair_cast import save, tracks_for
from shield_fit import GRIP
from stock_playback import checked_samples, sample_tracks, world_matrices, write_samples

# Local arm rotation offsets at mid-swing. Fit against the opposite glove
# surface and fade to zero at both source keys.
ARCS = {
    ("BeingLiftedPeasantC", 1): ("RightArm", [0.04371, 0.031695, -0.084171]),
    ("BeingDroppedPeasantC", 0): ("RightArm", [0.04371, 0.031695, -0.084171]),
    ("StrikingLeftSword", 4): ("RightArm", [-0.04045, 0.098375, -0.488555]),
    ("StrikingRoundRightSword", 5): ("RightArm", [-0.09025, 0.001889, -0.178469]),
    ("StrikingRoundRightSword", 7): ("RightArm", [-0.094104, 0.000928, 0.033817]),
    ("StrikingSemiroundRightSword", 5): ("RightArm", [-0.09025, 0.001889, -0.178469]),
    ("StrikingSemiroundRightSword", 7): ("RightArm", [-0.094104, 0.000928, 0.033817]),
    ("ParryingShield", 0): ("RightArm", [-0.011389, 0.044876, -0.088636]),
    ("DrinkingAle", 8): ("RightArm", [-0.02633, -0.063516, -0.072611]),
    ("TransitionCharging", 0): ("LeftArm", [0.008447, 0.063284, -0.076966]),
    ("TransitionCharging", 1): ("LeftArm", [-0.101871, 0.388217, -0.298178]),
    ("Special", 22): ("LeftArm", [0.061676, -0.06585, 0.043126]),
}


def contact(a, w, side, prop, px):
    p = w[:, a.names[prop]]
    gap = (w[:, a.names[side + "Grasp"], :3, 3] - p[:, :3, 3]) * px
    if prop == "Shield":
        gap -= p[:, :3, :3] @ GRIP
    return gap


PAIRS = [("Left", "Shield"), ("Right", "Sword")]


def export(src, dst, steps):
    a, d = subset(src, ("",))
    if (
        "playbackSubdivisions" in (a.a.asset.extras or {})
        or not {"RightGrasp", "LeftGrasp", "Shield", "Sword"} <= a.names.keys()
    ):
        raise ValueError("Expected the native shield finger rig")
    px = prop_scale(a, "Soldier A00")
    binary = bytearray(a.data)
    for c, doc in zip(a.a.animations, d["animations"], strict=True):
        tr = tracks_for(a, c)
        dense = sample_tracks(a, c, tr, steps)
        knots = set()
        for (n, k), (bone, vec) in ARCS.items():
            if c.name != n:
                continue
            knots.add(k)
            sl = slice(k * steps, (k + 1) * steps + 1)
            q = dense[bone, "rotation"]
            q[sl] = (
                Rotation.from_quat(q[sl])
                * Rotation.from_rotvec(
                    np.sin(np.linspace(0, np.pi, steps + 1))[:, None] * vec
                )
            ).as_quat()
        w = world_matrices(a, dense)
        for side, prop in PAIRS:
            key = side + "Curl1", "rotation"
            if key not in tr:
                continue
            held = Rotation.from_quat(tr[key]).magnitude() > 0.5
            gap = contact(a, w, side, prop, px)
            for k in np.flatnonzero(held[1:] & held[:-1]):
                sl = slice(k * steps, (k + 1) * steps + 1)
                if np.linalg.norm(gap[sl], axis=1).max() < 0.27 and k not in knots:
                    continue
                knots.add(k)
                delta = gap[sl] - np.linspace(
                    gap[k * steps], gap[(k + 1) * steps], steps + 1
                )
                dense[prop, "translation"][sl] += delta / px
        if knots:
            idx = np.array(
                [i for i in range(len(w)) if i % steps == 0 or i // steps in knots]
            )
            write_samples(a, d, binary, c, doc, dense, idx, steps)
    d["asset"].setdefault("extras", {})["playbackSubdivisions"] = steps
    save(dst, d, binary)


def check(src, dst, samples=6):
    a, _ = subset(src, ("",))
    px = prop_scale(a, "Soldier A00")
    b, _ = subset(dst, ("",))
    report = []
    for c, tr, idx, dense, w in checked_samples(a, b, px, samples):
        for side, prop in PAIRS:
            key = side + "Curl1", "rotation"
            if key not in tr:
                continue
            gap = np.linalg.norm(contact(b, w, side, prop, px), axis=1)
            held = Rotation.from_quat(tr[key]).magnitude() > 0.5
            for k in np.flatnonzero(held[1:] & held[:-1]):
                report.append(
                    (
                        float(gap[idx[k] * samples : idx[k + 1] * samples + 1].max()),
                        c.name,
                        side,
                        int(k),
                    )
                )

    if not report or max(report)[0] > 0.45:
        raise ValueError("Lost grip", sorted(report, reverse=True)[:5])
    return report


def run(src, dst, steps):
    if (
        src.stem not in ("Soldier A00", "Soldier A")
        or src.resolve() == dst.resolve()
        or steps < 2
    ):
        raise ValueError(
            "Use a native Soldier A bank, separate output, and at least two subdivisions"
        )
    dst.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        path = Path(tmp) / src.name
        export(src, path, steps)
        report = check(src, path)
        print(len(report), "sustained grips, largest gap", max(report))
        path.replace(dst)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    p.add_argument("--steps", type=int, default=12)
    args = p.parse_args()
    run(args.src, args.dst, args.steps)
