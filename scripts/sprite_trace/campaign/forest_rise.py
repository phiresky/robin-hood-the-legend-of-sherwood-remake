"""Robin's kip-up from a grounded rest, through hand support and flight.

The sprite clock skips from the back arch to the landing in two ticks.
Keep the airborne root motion in the GLB and leave sprite registration
independent of the distance covered by the body in world space.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator

import forest_back as back
import forest_fall as fall
from forest_combat import checked
from forest_sling import quiver
from skin import skin_rows

RISE = "StandingUp"
FRAMES = [
    [0, 0, 0],
    [2, 0, 0],
    [3, 0, 0],
    [2, 0, 0],
    [1, 0, 0],
    [1, 0, 0],
    [1, 0, 40],
    [3, 0, 0],
    [2, 0, 0],
    [0, 0, 0],
]
ACTIONS = {RISE: (49, FRAMES)}
TAKEOFF = 11
LANDING = 15
END = 24
ARMED_FRAMES = [[1, 0, 0], *FRAMES[1:]]


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def armed_path(rows, *, external_staff):
    """Keep the finger closure monotone on approach to a fixed grip."""
    steps = rows["steps"]
    base = fall.curve(rows, (END + 1), steps=steps, external_staff=external_staff)
    fingers = checked(rows["curl"], (steps * (END + 1) + 1, 2))
    curve = PchipInterpolator(base.x, fingers, extrapolate=False)

    def evaluate(t):
        values = base(t)
        values[..., -2:] = curve(t)
        return values

    return evaluate


def flight(data, start, end, steps):
    """The Y coordinate follows the fitted root only while off the ground."""
    ticks = np.arange(start * steps, end * steps + 1) / steps
    y = checked(data["altitude"], ticks.shape)
    path = CubicSpline(ticks, y, extrapolate=False)

    def altitude(t):
        return np.where((t > start) & (t < end), path(t), -np.inf)

    return altitude


def support(actor, world, px, skin):
    """The case takes the weight briefly between heel lift and palm contact."""
    low = np.fromiter(
        (quiver(actor, m, px)[0][:, 1].min() for m in world),
        dtype=float,
        count=len(world),
    )
    return np.minimum(low, fall.floor(actor, world, px, skin))


def match_rest(tracks, rest):
    """Remove rounding at the seam without hiding a mismatched pose."""
    if tracks.keys() != rest.keys():
        raise ValueError("Unexpected equipment at the start of the kip-up")
    for key, values in tracks.items():
        first = rest[key][-1]
        if key[1] == "rotation" and values[0] @ first < 0:
            first = -first
        if not np.allclose(values[0], first, atol=2e-5, rtol=2e-6):
            raise ValueError(f"Recovery does not start at rest for {key}")
        values[0] = first


def motions(actor, first, px, data, rest):
    skin = skin_rows(actor, np.arange(len(actor.v)))
    rows = data[RISE]
    steps = rows["steps"]
    path = fall.curve(rows, END, steps=steps)
    height = flight(rows, TAKEOFF, LANDING, steps)
    # Subdivide the fast initial tuck and rotation before foot contact.
    extra = np.r_[np.arange(0, 2 * 48), np.arange(11 * 48, 16 * 48)] / 48
    t, tr = fall.sample(
        actor,
        first,
        px,
        skin,
        path,
        END,
        altitude=height,
        extra_ticks=extra,
        support=support,
    )
    match_rest(tr, rest)
    return {RISE: (t, tr)}


def build(src, bank, dst):
    fall.append_falls(
        src, bank, dst, ACTIONS, motions, controls(), references=(back.REST,)
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("bank", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
