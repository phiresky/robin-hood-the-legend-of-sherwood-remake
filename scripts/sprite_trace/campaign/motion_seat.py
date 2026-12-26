"""Fit the crossbowmen's reversible sitting sequence to its seated endpoint."""

import argparse
import csv
from pathlib import Path

import numpy as np
from fidelity import embedded_frames
from finish_cast import run_pass
from motion_sit import DOWN, SIT, UP
from refine_soldiers import world
from repair_cast import tracks_for
from repair_guards import VIEWER
from repair_ranged import _arm, _put
from scipy.spatial.transform import Rotation, Slerp


def check_sequence(bank, forward, reverse, still):
    if len(forward) != 16 or not all(
        len(a) == 5 and a == b[::-1] and c and a[-1] == c[-1]
        for a, b, c in zip(forward, reverse, still, strict=True)
    ):
        raise ValueError(f"{bank} does not reuse the five sitting poses")


def repair(bank, clip, actor, tracks, original):
    clips = {a.name: a for a in actor.a.animations}
    down, up, seat = (clips[name] for name in (DOWN, UP, SIT))
    forward, reverse, still = (
        embedded_frames(VIEWER, bank, a.extras["actionId"]) for a in (down, up, seat)
    )
    check_sequence(bank, forward, reverse, still)
    descent = tracks_for(actor, down)
    seated = tracks_for(actor, seat)
    j = len(seat.extras["frames"]) - 1
    for key in tracks.keys() & seated.keys() & descent.keys():
        tracks[key][4 if clip.name == DOWN else 0] = seated[key][j]
        if key[1] == "rotation" and key[0].endswith(
            ("UpLeg", "Leg", "Foot", "ToeBase")
        ):
            turns = Rotation.from_quat([descent[key][1], seated[key][j]])
            middle = Slerp([1, 4], turns)([2, 3]).as_quat()
            if clip.name == DOWN:
                tracks[key][2:4] = middle
            else:
                tracks[key][1:3] = middle[::-1]

    # As the stock tips down the support hand lets go and rests on the knee.
    bind = actor.transforms()
    for i, (x, y, z, yaw, pitch, roll, grip) in enumerate(
        (
            (1, 34, 11, 24, 21, 0, -0.17),
            (0, 33, 11, 19, 22, 3, -0.17),
            (-1, 30, 10, 15, 27, 8, -0.16),
            (-5, 24, 7, -10, 48, 18, -0.10),
        )
    ):
        k = i if clip.name == DOWN else 4 - i
        axes = Rotation.from_euler("YXZ", [yaw, pitch, roll], degrees=True).as_matrix()
        center = np.array([x, y, z]) / 32
        pose = world(actor, tracks, k)
        offset = axes @ [0, -0.031, grip]
        center = (
            _arm(actor, tracks, pose, bind, 1.76, k, "Right", center + offset) - offset
        )
        support = (
            center + axes @ [0, -0.031, 0.067] if i < 3 else np.array([7, 26, 6]) / 32
        )
        _arm(actor, tracks, pose, bind, 1.76, k, "Left", support)
        _put(tracks, k, "Crossbow", center, axes)


def select(bank, actions):
    if not bank.startswith("Crossbowman") or not {DOWN, UP, SIT} <= actions:
        raise ValueError(f"Expected crossbowman sitting clips for {bank}")
    return {DOWN, UP}, repair, (SIT,)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prior", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("banks", nargs="+")
    args = parser.parse_args()
    for bank in args.banks:
        run_pass(bank, args.prior, args.root, "seat", select)
        with (args.root / "decisions" / (bank + ".csv")).open() as stream:
            accepted = {
                r["action"] for r in csv.DictReader(stream) if int(r["accepted"])
            }
        if accepted != {DOWN, UP}:
            raise ValueError(f"{bank} requires both sitting transitions to pass review")
