"""Little John's two-handed jump over a low cut.

The same raised pose appears twice. Keep the two projections identical,
but follow the arc of the moving body and staff through both instants.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicHermiteSpline, CubicSpline, PchipInterpolator
from scipy.spatial.transform import Rotation

import john_combat as combat
import john_guard as guard
from carryfit import subset
from forest_draw import pack
from forest_flight import center_of_mass
from forest_gait import place
from guard_restore_playback import read_tracks
from halberd import prop_scale
from john_gait import SIDES, SOLES, rotations
from shoulder_ready import replace_actions
from sprite_origin import NAME as ORIGIN
from stock_playback import world_matrices

NAME = "ParryingLowSword"
TICKS = (0, 2, 4, 7, 9, 11, 14, 16)
STEPS = 8
DT = 1 / (25 * STEPS)
KEYS = np.array(TICKS[:-1]) * STEPS
SAMPLES = np.arange(KEYS[-1] + 1)
LIFT, OFF, LAND, SETTLE = 16, 23, 98, 106


def clock(native):
    if not np.array_equal(native, np.asarray(TICKS, dtype="<f4") / 25):
        raise ValueError(f"Unexpected {NAME} pose times")
    # Keep one closing sample after the last two-tick hold.
    return np.r_[np.interp(SAMPLES, KEYS, native[:-1]), native[-1]]


def impulse(u, power):
    """Double integral of a unit-area force proportional to u**power * (1-u)."""
    return u ** (power + 2) * (1 - u * (power + 1) / (power + 3))


def flight(start, end, px):
    """Connect resting poses through takeoff, free flight and a softer landing.

    Evaluate the landing backwards from rest. The two velocities at the
    edges of free flight differ by gravity times flight duration. Solve
    for the launch velocity that also makes the positions agree.
    """
    push = OFF * DT
    brake = (SAMPLES[-1] - LAND) * DT
    duration = (LAND - OFF) * DT
    g = np.array([0.0, -9.81 * px, 0.0])
    rise = push * impulse(1, 4)
    fall = brake * impulse(1, 2)
    drift = (
        (brake**2 - push**2 - duration**2) / 2 + push * rise - (duration + brake) * fall
    )
    launch = (end - start + g * drift) / (rise + duration + fall)
    impact = launch + g * duration

    def support(origin, time, length, velocity, power):
        u = time[:, None]
        return (
            origin
            + 0.5 * g * u**2
            + (velocity - length * g) * length * impulse(u / length, power)
        )

    up = support(start, SAMPLES[: OFF + 1] * DT, push, launch, 4)
    down = support(end, (SAMPLES[-1] - SAMPLES[LAND:]) * DT, brake, -impact, 2)
    t = (SAMPLES[OFF + 1 : LAND, None] - OFF) * DT
    return np.vstack((up, up[-1] + launch * t + 0.5 * g * t**2, down))


def controls(route):
    data = json.loads(Path(__file__).with_suffix(".json").read_bytes())
    origin, rod, stance, joints = guard.controls()
    ends = [5, 0]
    # The apex is a single local pose even though the body travels between keys.
    travel = route[KEYS[4]] - route[KEYS[3]]

    def join(rows, middle, *, move=False):
        rows = np.asarray(rows, dtype=float)
        values = np.asarray(middle, dtype=float)
        if values.shape != (4, rows.shape[1]) or not np.isfinite(values).all():
            raise ValueError(f"Expected four finite {rows.shape[1]}-component poses")
        out = np.vstack((rows[0], values[[0, 1, 2, 2, 3]], rows[1]))
        if move:
            out[4, :3] += travel
        return out

    body = join(stance[ends, :3], data["hips"], move=True)
    anchor = join([origin, origin], data["origin"], move=True)
    rod = rod[ends]
    rod[:, :3] -= stance[ends, :3]
    staff = join(rod, data["staff"])
    grip = join(stance[ends, 5:], data["grip"])
    angles = {
        name: join(rows[ends], data["rotations"][name]) for name, rows in joints.items()
    }
    legs = {}
    for i, side in enumerate(SIDES):
        boot = combat.BOOTS[i]
        foot = np.tile(boot, (2, 1))
        values = np.insert(foot, 6, stance[ends, 3 + i], axis=1)
        poses = join(values, data[side.lower()], move=True)
        roll = np.asarray(data["roll"][side], dtype=float)
        if roll.shape != (9, 7) or not np.isfinite(roll).all():
            raise ValueError(f"Bad {side} boot support table")
        legs[side] = poses, roll
    return body, anchor, staff, grip, angles, legs


def blend(x, y, weight):
    """Limit overshoot while allowing the joints to carry through a held key."""
    clipped = PchipInterpolator(x, y).derivative()(x)
    clipped[[0, -1]] = 0
    smooth = CubicSpline(x, y, bc_type="clamped").derivative()(x)
    slopes = weight * smooth + (1 - weight) * clipped
    return CubicHermiteSpline(x, y, slopes)(SAMPLES)


def smooth(values, fixed, weight):
    """Minimize changes in velocity without sliding any planted sole."""
    d1 = np.diff(np.eye(len(values)), axis=0)
    d2 = np.diff(d1, axis=0)
    d3 = np.diff(d2, axis=0)
    cost = d2.T @ d2 + 0.05 * (d3.T @ d3) + 0.002 * (d1.T @ d1)
    free = np.flatnonzero(~fixed)
    normal = cost[np.ix_(free, free)] + weight**2 * np.eye(len(free))
    out = values.copy()
    out[free] -= np.linalg.solve(normal, (cost @ values)[free])
    return out


def foot_path(side, rows, roll):
    # Pitch controls the whole boot around the ball of the foot. The
    # table stores ankle XYZ, rotation vector and toe bend for that sole.
    support = CubicSpline(roll[:, 3], roll)

    def contact(angle):
        # Knee heading is interpolated separately across all seven poses.
        return np.insert(support(angle), 6, 0.0)

    if side == "Left":
        takeoff, landing = LIFT, LAND
        x = np.r_[KEYS[:-1], LAND, KEYS[-1]]
        y = np.vstack((rows[:-1], contact(29), rows[-1]))
    else:
        takeoff, landing = OFF, SETTLE
        x = np.r_[KEYS[:2], OFF, KEYS[2:-1], SETTLE, KEYS[-1]]
        y = np.vstack((rows[:2], contact(16), rows[2:-1], contact(6.9), rows[-1]))
    on_floor = (SAMPLES <= takeoff) | (SAMPLES >= landing)
    native = np.isin(SAMPLES, KEYS)
    fixed = on_floor | native
    path = blend(x, y, 0.36)
    planted = support(path[on_floor, 3])
    path[on_floor, :6] = planted[:, :6]
    path[on_floor, 7] = planted[:, 6]
    path[:, :3] = smooth(path[:, :3], fixed, 0.023)
    path[:, 3:] = smooth(path[:, 3:], fixed, 0.085)
    path[:, 6] = smooth(blend(KEYS, rows[:, 6], 0.74), native, 0.032)
    return path


def center(actor, world, px):
    return center_of_mass(actor, world, bow=False, quiver=False, hand="Curl2") * px


def motion(actor, px, first, last):
    ends = {k: np.stack([v[0], last[k][0]]) for k, v in first.items()}
    start, end = center(actor, world_matrices(actor, ends), px)
    route = flight(start, end, px)
    hips, anchor, staff, grip, angles, legs = controls(route)
    origin = blend(KEYS, anchor - hips, 0.6)
    body = blend(KEYS, hips - route[KEYS], 0.7) + route
    shaft = blend(KEYS, staff, 0.62)
    hands = blend(KEYS, grip, 0.14)
    tr = {key: np.tile(row[0], (len(body), 1)) for key, row in first.items()}
    for name, rows in angles.items():
        tr[name, "rotation"] = rotations(actor, name, blend(KEYS, rows, 0.58))
    tr["Staff", "rotation"] = rotations(actor, "Staff", shaft[:, 3:])

    def move():
        tr["Hips", "translation"] = body * (100 / px)
        tr["Staff", "translation"] = (body + shaft[:, :3]) / px
        return world_matrices(actor, tr)

    # The staff is rigid in hip space. Subsequent corrections move both
    # hands and the staff together, so one grip solve is sufficient.
    bind = actor.transforms()
    world = move()
    feet = {}
    for i, side in enumerate(SIDES):
        combat.lock_hand(actor, tr, world, px, side, hands[:, i])
        feet[side] = foot_path(side, *legs[side])
    # Moving the pelvis changes the knees, which also contribute mass.
    # Solve again until the body follows the arc with both ankles fixed.
    for _ in range(10):
        world = move()
        for side in SIDES:
            level = Rotation.from_rotvec(SOLES[side]).as_matrix()
            place(actor, bind, world, px, side, feet[side], tr, level=level)
        error = route - center(actor, world_matrices(actor, tr), px)
        if np.max(np.abs(error)) < 0.000015:
            break
        body += 1.14 * error
    else:
        raise ValueError("Jump balance did not converge")
    tr[ORIGIN, "translation"] = (body + origin) / px
    for key, row in tr.items():
        row[0] = first[key][0]
        row[-1] = last[key][0]
        tr[key] = np.vstack((row, row[-1]))
    return tr


def build(src, dst):
    if src.resolve() == dst.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the input rig intact")
    if src.stem != "LittleJohn":
        raise ValueError("Use LittleJohn.glb after the high parry")
    actor, doc = subset(src, ())
    clips = {c["name"]: c for c in doc["animations"]}
    _, first, _ = read_tracks(actor, clips[guard.HOLD])
    _, last, _ = read_tracks(actor, clips[guard.WAIT])
    if first.keys() != last.keys() or any(
        (side + "Curl1", "rotation") not in first for side in SIDES
    ):
        raise ValueError("Expected the shared two-handed guard")
    px = prop_scale(actor, src.stem)

    def make(name, native):
        return clock(native), motion(actor, px, first, last)

    replace_actions(
        actor,
        doc,
        dst,
        (NAME,),
        make,
        loops=(),
        finish=lambda dest, model, data: pack(model, data, dest),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
