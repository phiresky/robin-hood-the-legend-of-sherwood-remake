"""Fit Robin's strong straight strike and the change of lead foot."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

import forest_combat as combat
import forest_stage
from forest_draw import pack
from forest_exchange import join
from forest_guard import GUARD
from forest_stance import Leg, knee_direction
from guard_restore_playback import read_tracks
from halberd import prop_scale
from john_combat import blend
from john_gait import SIDES
from leg_posture import orientation

ACTION = "StrikingStraightStrongSword"
TICKS = np.array([0, 2, 5, 10, 12, 14, 20, 22])
ORDER = [0, 1, 2, 3, 4, 4, 5, 0]


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def check_clock(extra):
    frames = [[int(delay) - 1, 0, 0] for delay in np.diff(TICKS)]
    frames[4][2] = 95
    if (
        extra["actionId"] != 68
        or extra["actionDone"] != 5
        or extra["loop"]
        or extra["frames"] != frames
    ):
        raise ValueError(f"Unexpected strike clock, contact cue or sound for {ACTION}")


def foot_path(data, side, ticks):
    """Sample ankle XYZ, pitch, yaw and the intended sole height in pixels."""
    rows = data["feet"][side]
    path = combat.checked(rows, (len(rows), 7))
    if (
        len(rows) < 2
        or path[0, 0] != 0
        or path[-1, 0] != ticks[-1]
        or not np.all(np.diff(path[:, 0]) > 0)
        or np.any(path[:, -1] < 0)
    ):
        raise ValueError(f"Invalid {side} boot path")
    # Keep horizontal coordinates constant while a boot supports the body.
    values = blend(path[:, 0], path[:, 1:], 0, ticks)
    values[-1] = path[-1, 1:]
    return values


class Steps:
    """Hold each sole in world space while the sprite anchor follows the lunge."""

    def __init__(self, stance, data, ticks):
        self.ankle, self.frame, self.toe, self.lift = {}, {}, {}, {}
        for side in SIDES:
            path = foot_path(data, side, ticks)
            pitch, yaw, lift = path[:, 3:].T
            ankle = path[:, :3].copy()
            if side == "Left":
                for start, end in data["roll"]:
                    active = (ticks >= start) & (ticks <= end)
                    if not (0 <= start < end <= ticks[-1]) or not np.all(
                        (pitch[active] >= 0) & (pitch[active] <= 47)
                    ):
                        raise ValueError("Invalid left forefoot roll")
                    ankle[active] = stance.roll(pitch[active])
            turn = Rotation.from_euler("y", yaw[:, None], degrees=True).as_matrix()
            tilt = Rotation.from_euler("x", pitch[:, None], degrees=True).as_matrix()
            self.frame[side] = turn @ stance.foot[side] @ tilt
            self.ankle[side] = ankle
            self.lift[side] = lift
            # A raised heel bends the toes in the opposite direction. Keep
            # this rotation in foot space as the boot turns on the way down.
            foot = orientation(stance.bind[stance.actor.names[side + "Foot"]])
            key = side + "ToeBase", "rotation"
            toe = Rotation.from_quat(stance.first[key][0])
            bend = Rotation.from_euler(
                "x", -0.91 * np.clip(pitch[:, None], 0, 26), degrees=True
            )
            self.toe[key] = (
                Rotation.from_matrix(foot.T @ bend.as_matrix() @ foot) * toe
            ).as_quat()

    def place(self, stance, tr, world, knees, shift):
        tr.update(self.toe)
        for j, side in enumerate(SIDES):
            leg = Leg(stance.actor, stance.bind, world, stance.px, side)
            ankle = self.ankle[side].copy()
            ankle[:, 1] += shift[side]
            leg.place(tr, ankle, self.frame[side], knee_direction(knees[:, j]))


def samples(data):
    # Store landing instants explicitly. Extra keys around rapid knee
    # extension keep linear playback from lifting the planted sole.
    ticks = np.arange(TICKS[-1] * combat.STEPS + 1) / combat.STEPS
    extra = ticks[((ticks >= 11.5) & (ticks < 12)) | ((ticks >= 20.5) & (ticks < 22))]
    contacts = [row[0] for side in SIDES for row in data["feet"][side]]
    return np.unique(np.r_[ticks, extra + 0.5 / combat.STEPS, contacts])


def motion(stance, data):
    ticks = samples(data)
    steps = Steps(stance, data, ticks)
    tr = stance.motion(data, ORDER, ticks, movement=TICKS, steps=steps)
    join(stance, tr, ticks)
    first, last = np.searchsorted(ticks, [12, 14])
    for key, values in tr.items():
        values[[0, -1]] = stance.first[key][0]
        values[last] = values[first]
    return ticks / 25, tr


def build(src, bank, dst):
    actor, doc, clips, actions = forest_stage.prepare(src, bank, dst, [ACTION])
    check_clock(actions[ACTION][0])
    _, first, _ = read_tracks(actor, clips[GUARD])
    stance = combat.Stance(actor, first, prop_scale(actor, "RobinHood"))
    times, tr = motion(stance, controls())
    binary = bytearray(actor.data)
    forest_stage.append(doc, binary, ACTION, actions[ACTION], times, tr, copied=[0, -1])
    pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("bank", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
