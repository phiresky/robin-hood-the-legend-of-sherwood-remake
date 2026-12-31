"""Keep Little John's two-handed guard, parry and recovery on shared poses."""

import argparse
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicHermiteSpline, CubicSpline, PchipInterpolator

import john_combat as combat
from carryfit import subset
from forest_draw import pack
from guard_restore_playback import read_tracks
from halberd import prop_scale
from john_gait import SIDES, rotations
from shoulder_ready import replace_actions
from sprite_origin import NAME as ORIGIN
from stock_playback import world_matrices

WAIT = "WaitingSword"
ENTER = "TransitionWaitingSwordParryingSword"
HOLD = "ParryingSword"
LEAVE = "TransitionParryingSwordWaitingSword"
TICKS = {
    WAIT: (0, 7, 10, 13, 29, 34, 39),
    ENTER: (0, 1, 2, 3),
    HOLD: (0, 2),
    LEAVE: (0, 2, 3),
}
BREATH = 6
SWEEP = 12


def controls():
    return combat.controls(__file__, count=6, columns=7, staff=6)


def sample(keys, steps):
    parts = np.linspace(keys[:-1], keys[1:], steps, endpoint=False, axis=1)
    return np.r_[parts.ravel(), keys[-1]]


def curves(points):
    """Four breathing poses and a single two-part swing out of guard."""
    idle = points[[0, 1, 2, 3, 2, 1, 0]]
    ticks = np.asarray(TICKS[WAIT])
    slopes = PchipInterpolator(ticks, idle).derivative()(ticks)
    slopes[[0, -1]] = 0
    rest = CubicHermiteSpline(ticks, idle, slopes)(sample(ticks, BREATH))
    swing = CubicSpline([0, 1, 2], points[[0, 4, 5]], bc_type="clamped")(
        np.arange(1, 2 * SWEEP + 1) / SWEEP
    )
    return np.vstack([rest, swing])


def clock(name, native):
    if not np.array_equal(native, np.asarray(TICKS[name], dtype="<f4") / 25):
        raise ValueError(f"Unexpected {name} pose times")
    native = np.asarray(native, dtype=float)
    join = 6 * BREATH
    peak = join + 2 * SWEEP
    if name == WAIT:
        return sample(native, BREATH), np.arange(join + 1)
    if name == HOLD:
        return native, np.array([peak, peak])
    times = np.r_[sample(native[:-1], SWEEP), native[-1]]
    if name == ENTER:
        return times, np.r_[np.arange(join, peak + 1), peak]
    # The first recovery frame is already halfway out of the block.
    return times, np.r_[np.arange(join + SWEEP, join - 1, -1), join]


def paths(actor, px, source):
    origin, staff, stance, joints = controls()
    body = curves(stance)
    tr = {key: np.tile(row[0], (len(body), 1)) for key, row in source.items()}
    tr[ORIGIN, "translation"] = np.tile(origin / px, (len(body), 1))
    tr["Hips", "translation"] = body[:, :3] * (100 / px)
    for name, keys in joints.items():
        tr[name, "rotation"] = rotations(actor, name, curves(keys))
    path = curves(staff)
    tr["Staff", "translation"] = path[:, :3] / px
    tr["Staff", "rotation"] = rotations(actor, "Staff", path[:, 3:])

    world = world_matrices(actor, tr)
    combat.plant(actor, tr, world, px, body[:, 3:5])
    for i, side in enumerate(SIDES):
        combat.lock_hand(actor, tr, world, px, side, body[:, 5 + i])
    # Use the same stored pose at each end of the breathing loop.
    for values in tr.values():
        values[6 * BREATH] = values[0]
    return tr


def build(src, dst):
    if src.resolve() == dst.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the input rig intact")
    if src.stem != "LittleJohn":
        raise ValueError("Use LittleJohn.glb after the taunt")
    actor, doc = subset(src, ())
    clips = {c["name"]: c for c in doc["animations"]}
    _, source, _ = read_tracks(actor, clips[WAIT])
    if any((side + "Curl1", "rotation") not in source for side in SIDES):
        raise ValueError("Missing articulated staff grip")
    path = paths(actor, prop_scale(actor, src.stem), source)

    def make(name, native):
        times, rows = clock(name, native)
        return times, {key: values[rows] for key, values in path.items()}

    replace_actions(
        actor,
        doc,
        dst,
        TICKS,
        make,
        loops=(WAIT,),
        finish=lambda dest, model, data: pack(model, data, dest),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
