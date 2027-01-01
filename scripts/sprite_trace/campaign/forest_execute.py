"""Robin's turning staff finisher, including the kneel and recovery to guard.

The action uses the melee sword slot. Track the same physical end of the
staff throughout the turn and slide the hands along it as Robin crouches.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.spatial.transform import Rotation

import forest_combat as combat
import forest_fall as fall
import forest_stage
from forest_draw import pack
from forest_guard import GUARD
from forest_pack import attach
from forest_stance import register
from guard_restore_ik import turn
from guard_restore_playback import read_tracks
from halberd import prop_scale
from john_gait import rotations
from leg_posture import orientation
from skin import skin_rows
from sprite_origin import NAME as ORIGIN
from stock_playback import world_matrices

STRIKE = "ExecutingSword"
ACTIONS = {STRIKE: 75}
TICKS = np.array([0, 4, 8, 11, 14, 17, 24, 27, 31, 33, 35, 38, 41, 43])
IMPACT, HOLD = TICKS[9:11]
END = TICKS[-1]


def check_clock(extra):
    frames = [[int(t) - 1, 0, 0] for t in np.diff(TICKS)]
    frames[8][2] = 194
    if (
        extra["actionId"] != ACTIONS[STRIKE]
        or extra["actionDone"] != 10
        or extra["loop"]
        or extra["frames"] != frames
    ):
        raise ValueError(f"Unexpected strike clock or cue for {STRIKE}")


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def path(data):
    """The two impact sprites match in every direction. Use one control for
    both and meet it with zero velocity on the descent and the recovery.
    """
    t = np.asarray(data["ticks"], dtype=float)
    if (
        t.ndim != 1
        or not np.isfinite(t).all()
        or not np.all(np.diff(t) > 0)
        or not np.isin(TICKS, np.r_[t, HOLD]).all()
        or t[0] != 0
        or t[-1] != END
        or np.any((t > IMPACT) & (t <= HOLD))
    ):
        raise ValueError("Expected ordered controls through the strike and recovery")
    if set(data["joints"]) != set(fall.BONES):
        raise ValueError("Unexpected strike joints")
    n = len(t)

    def get(key, size):
        return combat.checked(data[key], (n, size))

    # Midpoint of the palms in the sprite frame, unit shaft direction,
    # then the distances of the left and right hands from the shaft center.
    staff = get("staff", 8)
    if (
        not np.allclose(np.linalg.norm(staff[:, 3:6], axis=1), 1, atol=2e-6)
        or np.any((staff[1:, 3:6] * staff[:-1, 3:6]).sum(1) <= 0)
        or np.any(abs(staff[:, 6:]) >= 32)
        or np.any(staff[:, 6] - staff[:, 7] < 7.0)
    ):
        raise ValueError("Invalid shaft direction or palm positions")
    values = np.column_stack(
        (
            get("travel", 2),
            get("hips", 3),
            combat.checked(data["phase"], (n,)),
            staff,
            get("bow", 9),
            get("mount", 6),
            *(combat.checked(data["joints"][name], (n, 3)) for name in fall.BONES),
        )
    )
    k = np.searchsorted(t, IMPACT)
    down = CubicSpline(
        t[: k + 1], values[: k + 1], bc_type="clamped", extrapolate=False
    )
    rise = CubicSpline(
        np.r_[HOLD, t[k + 1 :]], values[k:], bc_type="clamped", extrapolate=False
    )

    def evaluate(ticks):
        ticks = np.asarray(ticks, dtype=float)
        if (
            ticks.ndim != 1
            or not np.isfinite(ticks).all()
            or np.any((ticks < 0) | (ticks > END))
        ):
            raise ValueError("Time outside the strike")
        out = down(np.minimum(ticks, IMPACT))
        out[ticks >= IMPACT] = values[k]
        up = ticks > HOLD
        out[up] = rise(ticks[up])
        return out

    return evaluate


def motion(actor, first, px, data):
    sample = path(data)
    pivot = combat.checked(data["pivot"], (3,))
    skin = skin_rows(actor, np.arange(len(actor.v)))
    guard = world_matrices(actor, first)
    axis = orientation(guard[0, actor.names["Staff"]])[:, 1]

    def evaluate(ticks):
        travel, hips, phase, pole, bow, mount, angles = np.split(
            sample(ticks), [2, 5, 6, 14, 23, 29], axis=1
        )
        joints = dict(
            zip(
                fall.BONES,
                angles.reshape(len(ticks), -1, 3).swapaxes(0, 1),
                strict=True,
            )
        )
        # The unwrapped turn keeps the hips moving through the back view.
        residual = Rotation.from_rotvec(joints["Hips"], degrees=True)
        joints["Hips"] = (
            Rotation.from_euler("y", phase, degrees=True) * residual
        ).as_rotvec(degrees=True)
        direction = pole[:, 3:6] / np.linalg.norm(pole[:, 3:6], axis=1, keepdims=True)
        station = pole[:, 6:]
        center = pole[:, :3] - direction * station.mean(1, keepdims=True)
        rotation = turn(np.broadcast_to(axis, direction.shape), direction)
        staff = np.column_stack((center, np.degrees(rotation)))
        tr = combat.upper(actor, first, px, np.zeros_like(hips), hips, staff, joints)
        del tr[ORIGIN, "translation"]
        for name in fall.LEGS:
            tr[name, "rotation"] = rotations(actor, name, joints[name])
        combat.mount(first, tr, px, pivot, mount)
        combat.lock(actor, guard, tr, px, station)
        world = world_matrices(actor, tr)
        attach(tr, world[:, actor.names["Spine"]], px, first["Bow", "scale"][0], bow)
        register(tr, fall.floor(actor, world, px, skin), px, travel=travel)
        for key, values in tr.items():
            values[(ticks == 0) | (ticks == END)] = first[key][0]
        return tr

    # The rapidly changing direction at impact needs finer keys to keep
    # both palms aligned when the GLB player interpolates the channels.
    extra = np.concatenate(
        [
            np.arange(start * rate, stop * rate) / rate
            for start, stop, rate in (
                (0, 4, 24),
                (5, 11, 24),
                (25, 31, 24),
                (31, 33, 48),
                (38, 43, 24),
            )
        ]
    )
    ticks, tr = fall.grounded(actor, px, skin, END, evaluate, extra)
    combat.roll_with_hands(actor, tr)
    for key, values in tr.items():
        values[[0, -1]] = first[key][0]
    return ticks / 25, tr


def build(src, bank, dst):
    actor, doc, clips, actions = forest_stage.prepare(src, bank, dst, ACTIONS)
    check_clock(actions[STRIKE][0])
    _, guard, _ = read_tracks(actor, clips[GUARD])
    first = {key: values[:1] for key, values in guard.items()}
    times, tr = motion(actor, first, prop_scale(actor, "RobinHood"), controls())
    binary = bytearray(actor.data)
    forest_stage.append(doc, binary, STRIKE, actions[STRIKE], times, tr, copied=[0, -1])
    pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("bank", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
