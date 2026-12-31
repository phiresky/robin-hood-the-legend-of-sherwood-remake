"""Fit Robin's running takeoff, suspended staff jump and return to guard."""

import argparse
import json
from functools import partial
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

import forest_combat as combat
import forest_stage
from forest_draw import pack
from forest_exchange import join
from forest_guard import GUARD
from forest_lunge import foot_path
from guard_restore_playback import read_tracks
from halberd import prop_scale
from john_combat import blend
from john_gait import SIDES
from leg_posture import orientation
from stock_playback import world_matrices

LAUNCH = "TransitionWaitingSwordJumpingLongSword"
FLIGHT = "JumpingLongSword"
LAND = "TransitionJumpingLongSwordWaitingSword"
ACTIONS = {
    LAUNCH: (97, 3, [[1, 0, 0], [1, 0, 0], [1, 10, 0], [1, 10, 0]]),
    FLIGHT: (99, 0, [[1, 0, 0]]),
    LAND: (98, 4, [[1, 0, 0], [1, 15, 0], [1, 0, 40], [2, 10, 0], [0, 0, 0]]),
}
TICKS = np.array([0, 2, 4, 6, 8, 10, 12, 14, 16, 19])
ORDER = list(range(len(TICKS)))
PARTS = {LAUNCH: (0, 8), FLIGHT: (8, 10), LAND: (10, 20)}


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def check_clock(name, extra):
    number, done, frames = ACTIONS[name]
    if (extra["actionId"], extra["actionDone"], extra["loop"], extra["frames"]) != (
        number,
        done,
        False,
        frames,
    ):
        raise ValueError(f"Unexpected jump clock, travel or cue for {name}")


def advance(t):
    """Account for map travel during the final planted part of takeoff."""
    phase = np.clip((t - 2) / 2, 0, 1)
    return 10 * phase**2 * (1.44 - 0.44 * phase)


def steps(stance, data, ticks):
    paths = {side: foot_path(data, side, ticks) for side in SIDES}
    left, right = paths["Left"], paths["Right"]
    # Extra heel roll keeps the rear ankle within its range during compression.
    for start, end, amount in data["heel_roll"]:
        if not (0 <= start < end <= TICKS[-1]):
            raise ValueError("Invalid heel roll interval")
        phase = np.clip((ticks - start) / (end - start), 0, 1)
        left[:, 3] += amount * 16 * (phase * (1 - phase)) ** 2
    toe = (ticks <= 4) | (ticks >= 14)
    heel = ticks >= 12
    if not (
        np.all((0 <= left[toe, 3]) & (left[toe, 3] <= 47))
        and np.all((-34 <= right[heel, 3]) & (right[heel, 3] <= 0))
    ):
        raise ValueError("Jump pitch outside the calibrated sole range")
    left[toe, :3] = stance.roll(left[toe, 3])
    left[ticks <= 4, 2] -= advance(ticks[ticks <= 4])
    right[heel, :3] = stance.calibrate("Right")(right[heel, 3])
    return combat.Steps(stance, paths)


def grip(stance, tracks):
    """Preserve the shaft's roll relative to the closed right palm."""
    world = world_matrices(stance.actor, tracks)
    hand = stance.actor.names["RightHand"]
    staff = stance.actor.names["Staff"]
    socket = orientation(stance.guard[0, hand]).T @ orientation(stance.guard[0, staff])
    frame = orientation(world[:, hand]) @ socket
    axis = orientation(world[:, staff])[:, :, 1]
    if np.linalg.norm(axis - frame[:, :, 1], axis=1).max() > 1e-4:
        raise ValueError("The right hand lost the jump staff")
    tracks["Staff", "rotation"] = Rotation.from_matrix(frame).as_quat()


def samples():
    # As the heel settles, support switches from the back to the front of
    # the sole. Sample that short interval more closely for linear playback.
    base = np.arange(TICKS[-1] * 24 + 1) / 24
    contact = np.arange(int(13.75 * 120), 14 * 120) / 120
    return np.unique(np.r_[base, contact])


def motion(stance, data):
    ticks = samples()
    curl = blend(TICKS, combat.checked(data["curl"], (len(TICKS),)), 0, ticks)
    if np.any((curl < 0) | (curl > 1 + 1e-8)):
        raise ValueError("Invalid left-hand curl")
    tr = stance.motion(
        data,
        ORDER,
        ticks,
        movement=TICKS,
        hands=partial(combat.one_handed, curl=curl),
        steps=steps(stance, data, ticks),
    )
    grip(stance, tr)
    join(stance, tr, ticks, width=2, exit_only=True)
    for key, v in tr.items():
        v[-1] = stance.first[key][0]
        tr[key] = np.concatenate((v, v[-1:]))
    return np.r_[ticks, 20], tr


def build(src, bank, dst):
    actor, doc, clips, actions = forest_stage.prepare(src, bank, dst, tuple(ACTIONS))
    for name in ACTIONS:
        check_clock(name, actions[name][0])
    _, first, _ = read_tracks(actor, clips[GUARD])
    stance = combat.Stance(actor, first, prop_scale(actor, "RobinHood"))
    ticks, tr = motion(stance, controls())
    binary = bytearray(actor.data)
    # The game samples the single flight pose for as long as the crossing
    # requires. Continuous playback reaches the landing at its closing key.
    for name, (start, end) in PARTS.items():
        keep = (ticks >= start) & (ticks <= end)
        times = (ticks[keep] - start) / 25
        tracks = {k: v[keep] for k, v in tr.items()}
        forest_stage.append(
            doc,
            binary,
            name,
            actions[name],
            times,
            tracks,
            copied=[-2, -1] if name == LAND else slice(0),
        )
    pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("bank", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
