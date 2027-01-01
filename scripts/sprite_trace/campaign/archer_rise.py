"""Fit the Archer's three recoveries from unconsciousness.

The two armed actions share their first seven drawings. One continues to
the two-handed guard. The other turns toward the target and reaches over
the shoulder for an arrow. Preserve the separate event and sound clocks.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator
from scripts.third_person.actors import variant_names

import archer_falls as falls
import archer_forward as forward
import archer_stance as stance
import forest_stage
from forest_draw import pack
from forest_fall import check_clock, grounded
from guard_restore_playback import read_tracks
from halberd import prop_scale
from skin import skin_rows

UPRIGHT = "StandingUp"
GUARD = "StandingUpSword"
DRAW = "StandingUpBow"
COMMON = "CarryingBow"
BRANCH = 20
FRAMES = [
    [0, 0, 0],
    [2, 0, 0],
    [3, 0, 150],
    [4, 0, 0],
    [2, 0, 0],
    [3, 0, 159],
    [2, 0, 0],
    [1, 0, 0],
]
ACTIONS = {
    UPRIGHT: (49, [[delay, 0, 0] for delay, _, _ in FRAMES]),
    GUARD: (110, [*FRAMES, [0, 0, 150]]),
    DRAW: (117, [*FRAMES, [1, 0, 159], [1, 0, 0], [0, 0, 0]]),
}
INTERVALS = {
    UPRIGHT: (0, 25),
    COMMON: (0, BRANCH),
    GUARD: (BRANCH, 25),
    DRAW: (BRANCH, 29),
}


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def rows(record, name):
    """Check each segment before interpolating its rotations."""
    start, stop = INTERVALS[name]
    values = record.copy()
    t = np.asarray(values.pop("ticks"), dtype=float)
    if (
        t.ndim != 1
        or len(t) < 2
        or t[0] != start
        or t[-1] != stop
        or not np.isfinite(t).all()
        or np.any(np.diff(t) <= 0)
    ):
        raise ValueError(f"Unexpected control times for {name}")
    body, fingers = forward.rows(values, len(t))
    if name != UPRIGHT and np.any(fingers[:, 0] != 1):
        raise ValueError("The Archer must keep the bow in his left hand")
    return t, body, fingers


def transfer(t):
    """Bring the open right palm to the grip before closing the fingers."""

    def motion(ticks, values):
        return PchipInterpolator(ticks, values, extrapolate=False)(t)

    left = motion(
        [20, 22, 23, 23.5, 24, 24.5, 25],
        [falls.GRIP, 1.14, 2, 4.11, 8.35, 12.25, stance.STATIONS[0]],
    )
    right = motion(
        [20, 21.75, 22.75, 23, 23.5, 24, 25],
        [-10, -10, -9.75, -8.7, -5.62, stance.STATIONS[1], stance.STATIONS[1]],
    )
    grip = motion(
        [20, 22, 22.5, 23, 23.5, 23.75, 24, 25], [0, 0, 0.021, 0.067, 0.417, 0.91, 1, 1]
    )
    # Distances are through the opening opposite the palm. The shorter
    # thumb folds out of the way first as the bow goes into this opening.
    distance = motion(
        [20, 22.5, 23, 23.5, 23.75, 24, 24.25, 24.5, 24.75, 25],
        [7, 7, 6.25, 4.76, 3.06, 1.65, 0.91, 0.39, 0.104, 0],
    )
    thumb = motion([20, 22, 23, 23.45, 23.88, 25], [0.17, 0.186, 0.33, 0.768, 1, 1])
    return np.c_[left, right], np.c_[np.ones_like(t), grip], (thumb, distance)


def hands(name, t):
    """Return the travel along the wood, the contact weights and the thumb motion."""
    if name == GUARD:
        return transfer(t)
    left = np.full_like(t, falls.GRIP, dtype=float)
    if name == DRAW:
        left = PchipInterpolator(
            [20, 23, 25, 27, 29],
            [falls.GRIP, -0.81, -0.44, -0.21, -0.076],
            extrapolate=False,
        )(t)
    return (
        np.c_[left, t * 0],
        np.c_[np.full_like(t, float(name != UPRIGHT)), t * 0],
        None,
    )


def sample(actor, first, px, skin, name, data, velocity):
    """Use one common velocity at the branch and come to rest at the end."""
    start, stop = INTERVALS[name]
    times, body, fingers = data
    # Ease off the support under the back before the quick roll. A moving
    # first sample would make the first floor change coincide with the cue.
    left = (1, velocity) if start else "clamped"
    right = (1, velocity) if name == COMMON else "clamped"
    curve = CubicSpline(times - start, body, bc_type=(left, right), extrapolate=False)
    flex = PchipInterpolator(times - start, fingers, extrapolate=False)

    def evaluate(ticks):
        stations, holds, take = hands(name, ticks + start)
        return stance.pose(
            actor,
            first,
            px,
            skin,
            curve(ticks),
            flex(ticks),
            stations,
            holds,
            support=falls.support,
            transfer=take,
        )

    extra = forward.string_samples(curve, px)
    if name == GUARD:
        # A quick slide can move the glove by nearly a pixel while the
        # bow itself barely rotates. Also sample the middle of those spans.
        extra.extend((i + 0.5) / 12 for i in range(24, 60))
        extra = np.unique(np.round(extra, 10))
    ticks, tr = grounded(
        actor, px, skin, stop - start, evaluate, extra, support=falls.support
    )
    return ticks + start, tr


def motions(actor, clips, px, records):
    if set(records) != set(INTERVALS):
        raise ValueError("Expected three recoveries and the shared armed movement")
    first = forward.template(actor, clips)
    skin = skin_rows(actor, np.arange(len(actor.v)))
    data = {n: rows(r, n) for n, r in records.items()}
    _, body, _ = data[COMMON]
    # Both continuations plant the right boot at the split. Average their
    # initial velocities so the landing cannot carry it past the anchor.
    outgoing = []
    for name in (GUARD, DRAW):
        # The two pieces can choose opposite signs for the same quaternion.
        part = data[name][1]
        for q in (slice(-11, -7), slice(-4, None)):
            if body[-1, q] @ part[0, q] < 0:
                part[:, q] *= -1
        if not (
            np.array_equal(body[-1], part[0])
            and np.array_equal(data[COMMON][2][-1], data[name][2][0])
        ):
            raise ValueError(f"{name} must start at the shared pose")
        ticks = data[name][0]
        outgoing.append((part[1] - part[0]) / (ticks[1] - ticks[0]))
    velocity = np.mean(outgoing, axis=0)

    def segment(name):
        return sample(actor, first, px, skin, name, data[name], velocity)

    common, carry = segment(COMMON)
    paths = {}
    for name, hold, wait in (
        (UPRIGHT, falls.REST, stance.UPRIGHT),
        (GUARD, falls.HELD, stance.READY),
        (DRAW, "BeingUnconsciousBow", None),
    ):
        ticks, tracks = segment(name)
        if name != UPRIGHT:
            ticks = np.r_[common, ticks[1:]]
            tracks = {k: np.concatenate((carry[k], v[1:])) for k, v in tracks.items()}
        for index, other in ((0, hold), (-1, wait)):
            if other is None:
                continue
            _, pose, _ = read_tracks(actor, clips[other])
            if set(pose) != set(tracks):
                raise ValueError(f"Missing channels at the join with {other}")
            for k, v in tracks.items():
                v[index] = pose[k][0]
        if name != UPRIGHT:
            # Armed actions hold the final drawing for one more tick.
            ticks = np.r_[ticks, ticks[-1] + 1]
            tracks = {k: np.concatenate((v, v[-1:])) for k, v in tracks.items()}
        paths[name] = ticks, tracks
    return paths


def build(src, dst):
    actor, doc, clips, sources = forest_stage.prepare(src, src, dst, tuple(ACTIONS))
    if len(actor.v) != 33762 or variant_names(doc, "Archer") != [
        f"Archer{i:02}" for i in range(6)
    ]:
        raise ValueError("Expected the restored six-uniform Archer")
    for name in ACTIONS:
        check_clock(name, sources[name][0], ACTIONS)
    paths = motions(actor, clips, prop_scale(actor, "Archer00"), controls())
    binary = bytearray(actor.data)
    order = {name: i for i, name in enumerate(clips)}
    doc["animations"] = [c for c in doc["animations"] if c["name"] not in ACTIONS]
    for name, (ticks, tracks) in paths.items():
        copied = [0, -2, -1] if name == GUARD else [0, -1] if name == UPRIGHT else [0]
        forest_stage.append(
            doc, binary, name, sources[name], ticks / 25, tracks, copied=copied
        )
    doc["animations"].sort(key=lambda c: order[c["name"]])
    pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
