"""Stand Soldier B up from the equipped unconscious pose.

Both actions release the left gauntlet, brace on it, plant each boot,
then regrip over the helmet. They use different native clocks, sound cues
and final stances.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicHermiteSpline, CubicSpline, PchipInterpolator
from scipy.spatial.transform import Rotation

import forest_stage
import greatsword_falls as falls
from forest_draw import pack
from forest_fall import check_clock, grounded
from guard_restore_playback import read_tracks
from halberd import prop_scale
from skin import skin_rows
from sprite_origin import NAME as ORIGIN

UPRIGHT = "StandingUp"
SWORD = "StandingUpSword"
ACTIONS = {
    UPRIGHT: (
        49,
        [
            [0, 0, 0],
            [2, 0, 0],
            [2, 0, 0],
            [3, 0, 0],
            [2, 0, 123],
            [1, 0, 0],
            [1, 0, 0],
            [2, 0, 0],
            [1, 0, 0],
            [0, 0, 0],
        ],
    ),
    SWORD: (
        110,
        [
            [0, 0, 0],
            [1, 0, 0],
            [2, 0, 0],
            [2, 0, 0],
            [2, 0, 123],
            [1, 0, 0],
            [1, 0, 114],
            [2, 0, 0],
            [1, 0, 0],
            [1, 0, 0],
            [1, 0, 0],
            [0, 0, 0],
        ],
    ),
}
# Keep more controls where the palm slips past the crossguard, the boots
# exchange support and the fingers close in the overhead grip.
SHARED = np.r_[
    np.arange(16) / 16,
    np.arange(2, 14) / 2,
    np.arange(28, 44) / 4,
    np.arange(22, 32) / 2,
    np.arange(128, 144) / 8,
    np.arange(36, 43) / 2,
]
REGRIP = 18
TAIL = {UPRIGHT: 4, SWORD: 12}


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def rows(data, n):
    fingers = np.asarray(data["fingers"], dtype=float)
    if (
        fingers.shape != (n, 3)
        or not np.isfinite(fingers).all()
        or np.any((fingers < 0) | (fingers > [1.0, 2.0, 1.0]))
    ):
        raise ValueError("Invalid left finger, thumb or palm curve")
    tr = falls.rows({k: v for k, v in data.items() if k != "fingers"}, n)
    return tr, fingers


def clock(name):
    """Match common poses while allowing different distances between timestamps."""
    frames = ACTIONS[name][1]
    actual = np.cumsum([0] + [f[0] + 1 for f in frames[:-1]])
    reference = actual.copy()
    if name == SWORD:
        reference[2:4] += 1
        reference[4:] += 2
    rates = PchipInterpolator(actual, reference)(actual, 1)
    rates[:2] = 1.0
    return CubicHermiteSpline(actual, reference, rates, extrapolate=False)


def curves(data, name):
    n = TAIL[name]
    a, f = rows(data["lift"], len(SHARED))
    b, g = rows(data[name], n)
    time = np.r_[SHARED, SHARED[-1] + np.arange(1, n + 1) / 2]
    poses = np.concatenate([a, b])
    slopes = CubicSpline(time, poses, bc_type=("natural", "clamped"))(time, 1)
    # When the hand lands, the following control is eight times farther
    # away. Carrying the outgoing swing speed through it drives the
    # gauntlet into the thigh. Limit tangents at each change of spacing.
    corners = np.flatnonzero(np.diff(time, n=2)) + 1
    slopes[corners] = PchipInterpolator(time, poses)(time[corners], 1)
    body = CubicHermiteSpline(time, poses, slopes, extrapolate=False)
    hand = PchipInterpolator(time, np.concatenate([f, g]), extrapolate=False)
    return body, hand


def articulate(tr, controls, side="Left"):
    """Open the thumb independently to let the grip out before the elbow drops."""
    fingers, thumb, palm = controls.T
    for part in ("1", "2", "3", "Thumb"):
        key = side + "Curl" + part, "rotation"
        theta = Rotation.from_quat(tr[key][:1]).as_rotvec()
        fraction = thumb if part == "Thumb" else fingers
        tr[key] = Rotation.from_rotvec(fraction[:, None] * theta).as_quat()
    tr[side + "CurlPalm", "translation"] *= palm[:, None]


def sample(actor, first, px, skin, data, name):
    move = clock(name)
    body, hand = curves(data, name)
    end = int(move.x[-1])

    def evaluate(ticks):
        u = move(ticks)
        tr = falls.pose(
            actor,
            first,
            px,
            skin,
            body(u),
            left=(u >= REGRIP).astype(float),
            setup=lambda tr: articulate(tr, hand(u)),
        )
        if np.any(ticks == 0):
            for key, v in tr.items():
                v[ticks == 0] = first[key][0]
        return tr

    # Both clocks agree during the first tick. Preserve each control in
    # that fast release and the two ticks leading up to the overhead catch.
    extra = np.r_[np.arange(49) / 48, np.arange(49) / 24 + move.x[6]]
    return grounded(actor, px, skin, end, evaluate, extra)


def build(src, dst):
    actor, doc, clips, sources = forest_stage.prepare(src, src, dst, tuple(ACTIONS))
    for name in ACTIONS:
        check_clock(name, sources[name][0], ACTIONS)
    _, first, _ = read_tracks(actor, clips[falls.FAINT])
    if (ORIGIN, "translation") not in first or (
        "LeftCurlThumb",
        "rotation",
    ) not in first:
        raise ValueError("Expected the equipped backward fall and unconscious hold")
    px = prop_scale(actor, "Soldier B00")
    skin = skin_rows(actor, np.arange(len(actor.v)))
    data = controls()
    if set(data) != {"lift", UPRIGHT, SWORD}:
        raise ValueError("Expected the shared lift and two endings")
    paths = {name: sample(actor, first, px, skin, data, name) for name in ACTIONS}
    binary = bytearray(actor.data)
    falls.replace(doc, binary, sources, paths, {}, copied=slice(1))
    pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
