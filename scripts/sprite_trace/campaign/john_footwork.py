"""Plant Little John's boots through four combat movement loops.

Every facing of the two opposite actions uses the same six poses with
a different starting phase and clock. Fit both directions on one cycle.
Use a separate mass trajectory for each clock and solve the legs again
after each correction to the pelvis.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicHermiteSpline, CubicSpline, PchipInterpolator
from scipy.spatial.transform import Rotation

import john_combat as combat
from carryfit import subset
from forest_draw import pack
from forest_gait import place
from guard_restore_playback import read_tracks
from halberd import prop_scale
from john_gait import JOINTS, SIDES, SOLES, rotations
from john_guard import WAIT
from john_guard import controls as guard
from shoulder_ready import replace_actions
from skin import skin_batch, skin_rows
from sprite_origin import NAME as ORIGIN
from stock_playback import world_matrices

WALK, BACK = "WalkingSword", "WalkingBackwardsSword"
RIGHT, LEFT = "StrafingRightSword", "StrafingLeftSword"
PAIRS = {WALK: BACK, RIGHT: LEFT}
# Ticks measured from the guard pose in increasing phase, even on the
# reverse pass. That pose occurs at tick 11 on the reverse game clock.
TICKS = np.array([[0, 3, 5, 7, 10, 12, 14], [0, 2, 4, 7, 9, 11, 14]])
PHASE = TICKS.mean(axis=0)
STEPS = 8
SPAN = 14 * STEPS
U = np.arange(SPAN + 1) / STEPS
KEYS = (PHASE * STEPS).astype(int)
TRAVEL = 15


def check_clock(name, extra):
    reverse = name in PAIRS.values()
    distance = [0, 3, 3, 3, 3, 3]
    ticks = [0, 2, 4, 7, 9, 11, 14] if reverse else [0, 3, 5, 7, 10, 12, 14]
    frames = extra["frames"]
    if (
        not extra["loop"]
        or [f[1] for f in frames] != (distance[::-1] if reverse else distance)
        or not np.array_equal(np.diff(ticks), [f[0] + 1 for f in frames])
    ):
        raise ValueError(f"Unexpected combat clock or travel for {name}")


def clock(reverse):
    """Wrap one interval at each end for a continuous rate across the seam."""
    t = TICKS[int(reverse)]
    phase = np.r_[PHASE[-2] - 14, PHASE, PHASE[1] + 14]
    ticks = np.r_[t[-2] - 14, t, t[1] + 14]
    local = PchipInterpolator(phase, ticks)(U)
    local[KEYS] = t
    order = np.arange(len(U))
    if reverse:
        order = (KEYS[-2] - order) % SPAN
        play = (t[-2] - local[order]) % 14
        play[-1] = 14
    else:
        play = local
    return local, order, play / 25


def cycle(values, weight=1.0):
    values = np.asarray(values, dtype=float)
    y = np.concatenate([values, values[:1]])
    curve = CubicSpline(PHASE, y, bc_type="periodic")
    if weight == 1:
        return curve(U)
    p = PchipInterpolator(
        np.r_[PHASE[-2] - 14, PHASE, PHASE[1] + 14],
        np.concatenate([values[-1:], y, values[1:2]]),
    )
    slopes = weight * curve(PHASE, 1) + (1 - weight) * p(PHASE, 1)
    return CubicHermiteSpline(PHASE, y, slopes)(U)


def solve_leg(a, bind, world, px, side, leg, tr):
    level = Rotation.from_rotvec(SOLES[side]).as_matrix()
    place(a, bind, world, px, side, leg, tr, level=level)


def rear_sole(a, first, px):
    """Roll the extended boot across the leather in contact with the ground.

    The long step tips past the ball onto the end of the toe. Keep track
    of the changing support patch on the skinned mesh as the heel
    rises and the toe bends.
    """
    side = "Left"
    bind = a.transforms()
    foot = [a.names[side + part] for part in ("Foot", "ToeBase")]
    owner = np.asarray(a.ids)[a.j[np.arange(len(a.j)), a.w.argmax(axis=1)]]
    rows = skin_rows(a, np.flatnonzero(np.isin(owner, foot)))
    boot = np.asarray(combat.BOOTS[0])
    yaw, pitch, roll = Rotation.from_rotvec(boot[3:6], degrees=True).as_euler(
        "YXZ", degrees=True
    )
    angles = np.linspace(pitch, 68, 122)
    tilt = np.column_stack(
        [np.full_like(angles, yaw), angles, np.full_like(angles, roll)]
    )
    tr = {k: np.tile(row[0], (len(angles), 1)) for k, row in first.items()}
    legs = np.tile(np.insert(boot, 6, guard()[2][0, 3]), (len(angles), 1))
    legs[:, 3:6] = Rotation.from_euler("YXZ", tilt, degrees=True).as_rotvec(
        degrees=True
    )
    legs[:, 7] = np.minimum(angles - pitch + boot[6], 30)
    for _ in range(3):
        solve_leg(a, bind, world_matrices(a, tr), px, side, legs, tr)
        world = world_matrices(a, tr)
        v = skin_batch(rows, world[:, a.ids] @ a.inv) * px
        h = v[:, :, 1].min(1)
        low = np.maximum(0, 1 - (v[:, :, 1] - h[:, None]) / 0.12) ** 2
        weights = low[:-1] + low[1:]
        drift = (
            np.sum(np.diff(v, axis=0) * weights[:, :, None], axis=1)
            / weights.sum(1)[:, None]
        )
        drift[:, 1] = 0
        legs[1:, :3] -= np.cumsum(drift, axis=0)
        legs[:, 1] -= h
    return CubicSpline(legs[:, 3], legs)


def ease(start, end):
    u = np.clip((U - start) / (end - start), 0, 1)
    return u**2 * (3 - 2 * u)


def boot_path(data, side, axis, heel, forward):
    # The front foot leads moving forward. The rear foot leads circling.
    second = (side == "Left") == forward
    air = [4, 5] if second else [1, 2]
    phase = np.clip(U - (7 if second else 0), 0.18, 6.82)
    middle = np.asarray(data[side.lower()], dtype=float)

    def swing(start, mid, stop):
        path = np.vstack([start, mid, stop])
        return CubicSpline([0.18, 2.5, 4.5, 6.82], path, bc_type="clamped")(phase)

    if side == "Left":
        angles = np.asarray(data["heel"])
        fixed = heel(angles[air])[:, :3]
        pitch = cycle(angles, 0.48)
        if forward:
            # Lift the heel before the lunge reaches full extension.
            t = np.clip((U - 4.5) / 2.5, 0, 1)
            pitch += 2.2 * (4 * t * (1 - t)) ** 2
        path = heel(pitch)
    else:
        boot = np.asarray(combat.BOOTS[1])
        fixed = boot[:3]
        path = np.tile(np.insert(boot, 6, 0.0), (len(U), 1))
        tilt = swing(boot[3:], middle[:, 3:], boot[3:])
        path[:, 3:6], path[:, 7] = tilt[:, :3], tilt[:, 3]
        if forward:
            # Land with the forefoot under load and settle the heel.
            roll = combat.boot_roll(side)
            angle = 0.65 * ease(5, 6.9) * (1 - ease(11.2, 13.4))
            delta = roll(angle) - roll(0)
            path[:, :6] += delta[:, :6]
            path[:, 7] += delta[:, 6]
    stride = TRAVEL * axis
    # Ground coordinates of the two airborne poses. Each new stance
    # is exactly one full stride ahead of the previous one.
    offset = middle[:, :3] - fixed + np.outer(PHASE[air] / 14, stride)
    path[:, :3] += swing(np.zeros(3), offset, stride) - np.outer(U / 14, stride)
    path[:, 6] = cycle(np.asarray(data["knees"])[:, SIDES.index(side)], 0.86)
    return path


def upper(a, first, data, px):
    tr = {k: np.tile(row[0], (len(U), 1)).astype(float) for k, row in first.items()}
    tr["Hips", "translation"] = cycle(data["hips"]) * (100 / px)
    tr[ORIGIN, "translation"] = cycle(data["origin"]) / px
    staff = cycle(data["staff"])
    tr["Staff", "translation"] = staff[:, :3] / px
    tr["Staff", "rotation"] = rotations(a, "Staff", staff[:, 3:])
    for name in ("Hips", *JOINTS):
        tr[name, "rotation"] = rotations(a, name, cycle(data["rotations"][name]))
    world = world_matrices(a, tr)
    for side, station in zip(SIDES, guard()[2][0, 5:], strict=True):
        combat.lock_hand(a, tr, world, px, side, station)
    return tr


def follow_mass(a, px, tr, feet, route):
    """Move the upper body and staff together while keeping each boot planted."""
    bind = a.transforms()
    for _ in range(10):
        world = world_matrices(a, tr)
        for side in SIDES:
            solve_leg(a, bind, world, px, side, feet[side], tr)
        residual = route - combat.center(a, world_matrices(a, tr), px)
        if np.max(np.abs(residual)) < 0.00001:
            return
        shift(tr, 1.16 * residual / px)
    raise ValueError("Combat balance did not converge")


def balanced(a, first, px, tr, feet, axis, mass, reverse):
    """Follow a separate, periodic center of mass curve on each clock."""
    ticks, order, time = clock(reverse)
    base = combat.center(a, world_matrices(a, {k: r[:1] for k, r in first.items()}), px)
    route = base + CubicSpline(
        np.arange(15), np.vstack([np.zeros(3), mass, np.zeros(3)]), bc_type="periodic"
    )(ticks)
    # The boot targets use the mean clock. Solve in those coordinates
    # first so retiming the stride cannot add a second acceleration.
    correction = np.outer((U - ticks) / 14, TRAVEL * axis)
    follow_mass(a, px, tr, feet, route - correction)
    # Keep a planted boot still under uniform root travel in a GLB
    # viewer. Registration removes this offset for the sprite renderer.
    shift(tr, correction / px)
    for key, row in tr.items():
        row[[0, -1]] = first[key][0]
    return time, {k: r[order] for k, r in tr.items()}


def shift(tr, delta):
    for name in ("Hips", "Staff", ORIGIN):
        tr[name, "translation"] += delta * (100 if name == "Hips" else 1)


def build(src, dst):
    if src.resolve() == dst.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the input rig intact")
    if src.stem != "LittleJohn":
        raise ValueError("Use LittleJohn.glb after the guard pass")
    a, doc = subset(src, ())
    clips = {c["name"]: c for c in doc["animations"]}
    _, first, _ = read_tracks(a, clips[WAIT])
    px = prop_scale(a, src.stem)
    data = json.loads(Path(__file__).with_suffix(".json").read_bytes())
    heel = rear_sole(a, first, px)
    paths = {}
    for name, other in PAIRS.items():
        guide = data[name]
        forward = name == WALK
        axis = np.array([0.0, 0.0, 1.0]) if forward else np.array([1.0, 0.0, 0.0])
        feet = {side: boot_path(guide, side, axis, heel, forward) for side in SIDES}
        common = upper(a, first, guide, px)
        for rev, key in enumerate((name, other)):
            check_clock(key, clips[key]["extras"])
            tr = {k: r.copy() for k, r in common.items()}
            paths[key] = balanced(
                a, first, px, tr, feet, axis, guide["balance"][rev], bool(rev)
            )

    def make(name, native):
        times, tr = paths[name]
        keys = KEYS
        if name in PAIRS.values():
            keys = np.r_[KEYS[-2] - KEYS[-2::-1], SPAN]
        if not np.array_equal(times[keys].astype("<f4"), native):
            raise ValueError(f"Changed a native time in {name}")
        return times, tr

    replace_actions(
        a,
        doc,
        dst,
        tuple(paths),
        make,
        loops=tuple(paths),
        finish=lambda dest, model, binary: pack(model, binary, dest),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
