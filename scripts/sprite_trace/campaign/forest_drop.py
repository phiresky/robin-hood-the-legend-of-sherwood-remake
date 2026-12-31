"""Forest Robin releases his staff, goes down on both knees and falls across it.

DyingSword is the melee action ID. In this costume the weapon is a staff.
The original views put one end on the floor at tick 3, then the whole
shaft at tick 8. The hands pull away as the weapon falls between the legs.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.spatial.transform import Rotation

import forest_fall as fall
from guard_restore_ik import turn
from skin import skin_rows

DROP = "DyingSword"
REST = "BeingDeadSword"
ACTIONS = {
    DROP: (
        105,
        [
            [2, 0, 0],
            [2, 0, 0],
            [1, 6, 0],
            [3, 6, 0],
            [2, 6, 0],
            [1, 6, 0],
            [2, 6, 0],
            [1, 0, 0],
        ],
    ),
    REST: (106, [[1, 0, 0]]),
}
END = 20
IMPACT = 3
FLAT = 8
RADIUS = 0.825  # Include the raised bands around the shaft.
HALF_LENGTH = 35.0


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def unit(v):
    return v / np.linalg.norm(v, axis=-1, keepdims=True)


def swing(a, b, fraction):
    """Sweep a rigid axis through the shorter arc."""
    angle = np.arccos(np.clip(a @ b, -1.0, 1.0))
    return (
        np.outer(np.sin((1 - fraction) * angle), a)
        + np.outer(np.sin(fraction * angle), b)
    ) / np.sin(angle)


def support(vertical):
    return HALF_LENGTH * vertical + RADIUS * np.sqrt(1 - vertical**2) + 0.004


def trajectory(ticks, px):
    """Return center in world pixels and signed shaft direction."""
    t = np.asarray(ticks, dtype=float)
    if t.ndim != 1 or not np.isfinite(t).all() or np.any((t < 0) | (t > END)):
        raise ValueError("Invalid staff drop time")
    a = unit(np.array([0.1569, 0.9055, 0.3910]))
    b = unit(np.array([0.0385, 0.6893, 0.7235]))
    forward = np.array([0.0, 0.0, 1.0])
    air = t < IMPACT
    f = np.clip((t - IMPACT) / (FLAT - IMPACT), 0.0, 1.0)
    direction = np.empty((len(t), 3))
    direction[air] = swing(a, b, t[air] / IMPACT)
    direction[~air] = swing(b, forward, f[~air])
    # The tip swings slightly to the left of the leading knee.
    direction[:, 0] -= 0.033 * 4 * f * (1 - f)
    direction = unit(direction)

    start = np.array([4.24, 38.93, 14.18])
    contact = np.array([-0.055, support(b[1]), 19.5])
    gravity = 9.81 * px / 25**2
    velocity = (contact - start) / IMPACT
    velocity[1] += 0.5 * gravity * IMPACT
    center = start + np.outer(t, velocity)
    center[:, 1] -= 0.5 * gravity * t**2

    # As the pole tips over, let the lower end slide on the ground.
    dt = t[~air] - IMPACT
    center[~air, 0] = contact[0] + 0.065 * dt
    center[~air, 1] = support(direction[~air, 1])
    center[~air, 2] = contact[2] + dt * (0.76 + 0.056 * dt)
    # Once both ends touch, friction brings the shaft to rest.
    flat = t >= FLAT
    duration = END - FLAT
    elapsed = t[flat] - FLAT
    glide = elapsed * (1 - elapsed / (2 * duration))
    center[flat, 0] = 0.27 + 0.005 * glide
    center[flat, 2] = 24.7 + 1.32 * glide
    return center, direction


def curve(data):
    ticks = np.arange(4 * END + 1) / 4
    y = fall.rows(data, len(ticks), external_staff=True)
    start = (y[1] - y[0]) * 4
    start[-2:] = 0
    return CubicSpline(
        ticks, y, bc_type=((1, start), (1, np.zeros_like(start))), extrapolate=False
    )


def motions(actor, first, px, data):
    skin = skin_rows(actor, np.arange(len(actor.v)))
    t, tr = fall.sample(actor, first, px, skin, curve(data), END)
    center, direction = trajectory(t, px)
    forward = np.broadcast_to([0.0, 0.0, 1.0], direction.shape)
    tr["Staff", "translation"] = center / px
    tr["Staff", "rotation"] = (
        Rotation.from_rotvec(turn(forward, direction))
        * Rotation.from_quat(fall.FORWARD)
    ).as_quat()
    resting = {k: v[-1:] for k, v in tr.items()}
    return {DROP: (t, tr), REST: (np.zeros(1), resting)}


def build(src, bank, dst):
    fall.append_falls(src, bank, dst, ACTIONS, motions, controls())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("bank", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
