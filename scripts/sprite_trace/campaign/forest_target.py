"""Add Robin's two-handed practice strike on the seven-frame game clock."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline

import forest_combat as combat
import forest_stage
from forest_draw import pack
from forest_guard import GUARD
from forest_pack import attach
from guard_restore_playback import read_tracks
from halberd import prop_scale
from john_combat import blend
from john_gait import JOINTS, SIDES
from stock_playback import world_matrices

NAME = "HittingTarget"
TICKS = np.array([0, 2, 5, 7, 10, 12, 14, 16])
# Frame four repeats the impact. The last two frames unwind to the start.
ORDER = [0, 1, 2, 3, 3, 1, 0]
STEPS = 12


def check_clock(extra):
    if (
        extra["actionId"] != 139
        or extra["actionDone"] != 4
        or extra["loop"]
        or extra["frames"] != [[int(t) - 1, 0, 0] for t in np.diff(TICKS)]
    ):
        raise ValueError("Unexpected practice strike clock or event")


def checked(data, shape):
    values = np.asarray(data, dtype=float)
    if values.shape != shape or not np.isfinite(values).all():
        raise ValueError(f"Expected finite practice strike controls of shape {shape}")
    return values


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def curves(data, ticks):
    def curve(values, *size):
        rows = checked(values, (4, *size))
        return blend(TICKS[:-1], rows[ORDER], 0.116, ticks)

    angles = {name: curve(data["joints"][name], 3) for name in ("Hips", *JOINTS)}
    staff = curve(data["staff"], 6)
    # Pass around the chest on the way back. The two-tick return from
    # impact is shorter than the five-tick approach and needs its own arc.
    time, pole, left, right = zip(*data["swing"], strict=True)
    time = checked(time, (len(time),))
    if time[0] != 0 or time[-1] != TICKS[-2] or np.any(np.diff(time) <= 0):
        raise ValueError("The strike controls must span the moving interval")

    def offset(values, width):
        return CubicSpline(
            time, checked(values, (len(time), width)), bc_type="clamped"
        )(ticks)

    staff += offset(pole, 6)
    for side, arm in zip(SIDES, (left, right), strict=True):
        delta = offset(arm, 12)
        for j, part in enumerate(("Shoulder", "Arm", "ForeArm", "Hand")):
            angles[side + part] += delta[:, j * 3 : j * 3 + 3]
    return (
        curve(data["origin"], 3),
        curve(data["hips"], 3),
        staff,
        angles,
        curve(data["knees"], 2),
        curve(data["heel"]),
    )


def recovery(ticks):
    """Spread the fast return over both ticks without shifting either key."""
    u = np.clip((ticks - 10) / 2, 0, 1)
    return ticks + 3.06 * u**2 * (1 - u) ** 2 * (1 - 2 * u)


def motion(actor, first, px, data):
    if not 34.44 < px < 34.47 or any(
        (s + "Curl1", "rotation") not in first for s in SIDES
    ):
        raise ValueError("Use the articulated forest model with the staff guard")
    stance = combat.Stance(actor, first, px)
    # The last interval holds the opening stance. The actor can also
    # freeze its first frame while turning toward the target.
    clock = np.arange(TICKS[-1] * STEPS + 1) / STEPS
    ticks = np.minimum(clock, TICKS[-2])
    phase = recovery(ticks)
    origin, hip, staff, angles, knees, pitch = curves(data, phase)
    tr = combat.upper(actor, first, px, origin, hip, staff, angles)
    # Keep the rear hand anchored. The leading hand slides along the pole
    # as Robin draws it in and pushes it away.
    stations = checked(data["grip"], (4, 2))
    grip = blend(TICKS[:-1], stations[ORDER], 0.116, phase)
    combat.lock(actor, stance.guard, tr, px, grip)
    # Local handle, orientation and string contact at quarter-tick intervals.
    bow = CubicSpline(
        np.arange(57) / 4, checked(data["bow"], (57, 9)), bc_type="clamped"
    )(ticks)
    spine = world_matrices(actor, tr)[:, actor.names["Spine"]]
    attach(tr, spine, px, first["Bow", "scale"][0], bow)
    route = CubicSpline(
        np.arange(15), checked(data["mass"], (15, 3)), bc_type="clamped"
    )(ticks)
    stance.balance(tr, knees, pitch, route)
    # Keep identical native poses byte-for-byte equal through float32 export.
    for values in tr.values():
        values[10 * STEPS] = values[7 * STEPS]
        values[12 * STEPS] = values[2 * STEPS]
        values[14 * STEPS :] = values[0]
    return clock / 25, tr


def build(src, bank, dst):
    actor, doc, clips, actions = forest_stage.prepare(src, bank, dst, (NAME,))
    check_clock(actions[NAME][0])
    _, first, _ = read_tracks(actor, clips[GUARD])
    times, values = motion(actor, first, prop_scale(actor, "RobinHood"), controls())
    binary = bytearray(actor.data)
    forest_stage.append(doc, binary, NAME, actions[NAME], times, values)
    pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("bank", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
