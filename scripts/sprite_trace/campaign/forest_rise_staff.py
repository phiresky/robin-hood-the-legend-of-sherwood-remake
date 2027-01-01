"""Robin vaults from the armed rest into the two-handed guard.

The middle five sprites reuse the empty-handed recovery. In 3D the right
hand carries the shaft until the left hand catches it. The right hand then
swings below the face for two images before reaching back up to the grip.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator
from scipy.spatial.transform import Rotation

import forest_combat as combat
import forest_fall as fall
import forest_knockback as knockback
import forest_rise as rise
from leg_posture import orientation
from skin import skin_rows
from stock_playback import world_matrices

RISE = "StandingUpSword"
FRAMES = [[1, 0, 0], *rise.FRAMES[1:]]
ACTIONS = {RISE: (110, FRAMES)}
TAKEOFF = rise.TAKEOFF + 1
LANDING = rise.LANDING + 1
END = rise.END + 1


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def path(rows, *, external_staff=True):
    """Keep the finger closure monotone on approach to a fixed grip."""
    steps = rows["steps"]
    base = fall.curve(rows, END, steps=steps, external_staff=external_staff)
    fingers = combat.checked(rows["curl"], (steps * END + 1, 2))
    curve = PchipInterpolator(base.x, fingers, extrapolate=False)

    def evaluate(t):
        values = base(t)
        values[..., -2:] = curve(t)
        return values

    return evaluate


def swing(rows):
    """Shaft path in sprite coordinates from the catch to the guard."""
    steps = rows["steps"]
    times = np.arange(LANDING * steps, END * steps + 1) / steps
    values = combat.checked(rows["swing"], (len(times), 6))
    start = steps * (values[1] - values[0])
    return CubicSpline(
        times, values, bc_type=((1, start), (1, np.zeros(6))), extrapolate=False
    )


def catch(actor, first, px, rows):
    follow = swing(rows)
    guard = world_matrices(actor, {k: v[:1] for k, v in first.items()})
    pole = guard[0, actor.names["Staff"]]
    direction = orientation(pole)[:, 1]
    station = np.array(
        [
            (guard[0, actor.names[side + "Grasp"], :3, 3] - pole[:3, 3]) @ direction
            for side in ("Left", "Right")
        ]
    )

    def hold(tr, ticks):
        u = np.clip((ticks - LANDING + 2) / 2, 0, 1)
        offset = u * u * (3 - 2 * u) * station[1]
        knockback.grip(actor, first, tr, offset=offset)
        planted = ticks >= LANDING
        count = np.count_nonzero(planted)
        if count:
            landing = {k: v[planted] for k, v in tr.items()}
            a = follow(ticks[planted])
            landing["Staff", "translation"] = a[:, :3] / px
            landing["Staff", "rotation"] = (
                Rotation.from_rotvec(a[:, 3:], degrees=True)
                * Rotation.from_quat(fall.FORWARD)
            ).as_quat()
            combat.lock(
                actor,
                guard,
                landing,
                px,
                np.broadcast_to(station * px, (count, 2)),
                sides=("Left",),
            )
            for key, values in landing.items():
                tr[key][planted] = values

    return hold


def motions(actor, first, px, data, rest):
    rows = data[RISE]
    skin = skin_rows(actor, np.arange(len(actor.v)))
    height = rise.flight(rows, TAKEOFF, LANDING, rows["steps"])
    extra = (
        np.r_[
            np.arange(0, 3 * 48),
            np.arange(12 * 48, 18 * 48),
            np.arange(24 * 48, 25 * 48),
        ]
        / 48
    )
    t, tr = fall.sample(
        actor,
        first,
        px,
        skin,
        path(rows),
        END,
        staff_grip=catch(actor, first, px, rows),
        altitude=height,
        extra_ticks=extra,
        support=rise.support,
    )
    rise.match_rest(tr, rest)
    return {RISE: (t, tr)}


def build(src, bank, dst):
    fall.append_falls(
        src, bank, dst, ACTIONS, motions, controls(), references=(knockback.REST,)
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("bank", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
