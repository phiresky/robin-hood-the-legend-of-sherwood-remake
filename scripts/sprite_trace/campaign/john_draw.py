"""Take Little John's staff off his back, enter guard and stow it again.

The eight registered poses are shared in reverse order. Fit one motion in
their mean time, then map it to each clip's native waits. Use the actual
elapsed time for the short split step so the faster draw has a lower arc.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator
from scipy.spatial.transform import Rotation

import john_combat as combat
from carryfit import subset
from forest_draw import pack
from forest_gait import place
from guard_restore_ik import turn, unit
from guard_restore_playback import read_tracks
from halberd import prop_scale
from john_gait import SIDES, SOLES, rotations
from john_guard import WAIT
from john_low_parry import center
from shoulder_ready import STAND, replace_actions
from sprite_origin import NAME as ORIGIN
from stock_playback import world_matrices

UP = "TransitionRaisingSword"
DOWN = "TransitionLoweringSword"
TICKS = {
    UP: (0, 1, 3, 6, 9, 12, 14, 16, 18),
    DOWN: (0, 2, 4, 6, 9, 12, 15, 17, 18),
}
# Twelve subdivisions per mean game tick. Double the sampling around the
# fingers so linear viewers can play both catches without cutting corners.
KEYS = np.array([0, 18, 48, 84, 120, 150, 174, 198])
U = np.r_[0:52:0.5, 52:173, 173:198.5:0.5]
TAKE = KEYS[2]
LAND = 54
STATION = 6.24


def clock(name, native):
    if not np.array_equal(native, np.asarray(TICKS[name], dtype="<f4") / 25):
        raise ValueError(f"Unexpected {name} pose times")
    samples = U if name == UP else U[-1] - U[::-1]
    keys = KEYS if name == UP else KEYS[-1] - KEYS[::-1]
    t = PchipInterpolator(keys, native[:-1])(samples)
    t[np.searchsorted(samples, keys)] = native[:-1]
    return np.r_[t, native[-1]]


def checked(rows, cols, count=KEYS.size):
    x = np.asarray(rows, dtype=float)
    if x.shape != (count, cols) or not np.isfinite(x).all():
        raise ValueError(f"Expected {count} finite {cols}-component controls")
    return x


def blend(rows, weight):
    return combat.blend(KEYS, rows, weight, U)


def shaft_orientation(first, last, axis):
    """Transport the roll along the shaft, then ease into guard's final roll."""
    # The shaft and its two end caps are symmetric about local X. Reverse
    # the end labels in the upright pose so the lower hand can keep one
    # material point as the staff swings over the shoulder.
    upright = first * Rotation.from_rotvec([np.pi, 0, 0])
    axis[0] = upright.as_matrix()[:, 1]
    axis[-1] = last.as_matrix()[:, 1]
    swing = Rotation.from_rotvec(turn(axis[:-1], axis[1:]))
    pose = upright
    path = [pose.as_quat()]
    for move in swing:
        pose = move * pose
        path.append(pose.as_quat())
    residual = (pose.inv() * last).as_rotvec()
    t = U / U[-1]
    roll = Rotation.from_rotvec(np.outer(t**2 * (3 - 2 * t), residual))
    return (Rotation.from_quat(path) * roll).as_quat()


def shaft(rows, start, end):
    center = blend(rows[:, :3], 0.84)

    def lift(a, b, delta):
        # Clear the cape at the reach and as the near end pivots past the belt.
        t = np.clip((U - a) / (b - a), 0, 1)
        center[:] += np.outer((4 * t * (1 - t)) ** 2, delta)

    lift(0, 18, (0.06, 0.12, -0.79))
    lift(48, 75, (0.22, 0.96, -0.77))
    lift(48, 70, (0.26, 0.2, -0.4))
    direction = unit(blend(rows[:, 3:], 0.97))
    return center, shaft_orientation(start, end, direction)


def arm(actor, tr, last, side, data):
    # Each row holds a phase and four joint rotations in degrees. The
    # extra keys place the open hand around the wood before closing it.
    arm = checked(data["arm"], 13, len(data["arm"]))
    angles = CubicSpline(arm[:, 0], arm[:, 1:], bc_type="clamped")(U)
    for i, part in enumerate(("Shoulder", "Arm", "ForeArm", "Hand")):
        name = side + part
        tr[name, "rotation"] = rotations(actor, name, angles[:, 3 * i : 3 * i + 3])

    curl = checked(data["curl"], 3, len(data["curl"]))
    phase = np.maximum(U, curl[0, 0])
    guide = PchipInterpolator(curl[:, 0], curl[:, 1:])(phase)
    catch = CubicSpline(curl[:, 0], curl[:, 1:], bc_type="clamped")(phase)
    active = U >= 169 if side == "Left" else U <= TAKE
    factors = np.where(active[:, None], catch, guide)
    t = np.minimum(U / KEYS[1], 1)
    amount = t**2 * (3 - 2 * t)
    for key in tr:
        node, _ = key
        if not node.startswith(side + "Curl"):
            continue
        initial = Rotation.from_quat(tr[key][0]).as_rotvec()
        grip = Rotation.from_quat(last[key][0]).as_rotvec()
        target = factors[:, int("Thumb" in node)]
        path = np.outer(1 - amount, initial) + np.outer(amount * target, grip)
        tr[key] = Rotation.from_rotvec(path).as_quat()


def stride(side, rows):
    foot = blend(rows, 0.28)
    foot[:, 6] = blend(rows[:, 6], 0.7)
    moving = U >= TAKE
    if side == "Left":
        support = combat.boot_roll(side)(foot[moving, 3])
        foot[moving, :6] = support[:, :6]
        foot[moving, 7] = support[:, 6]
    else:
        foot[moving, :6] = rows[-1, :6]
        foot[moving, 7] = 0
    return foot


def motion(actor, px, first, last):
    data = json.loads(Path(__file__).with_suffix(".json").read_bytes())
    tr = {k: np.tile(row[0], (len(U), 1)).astype(float) for k, row in first.items()}
    for name in ("Hips", "Spine02", "Spine01", "Spine", "neck", "Head"):
        angles = blend(checked(data["body"][name], 3), 0.65)
        tr[name, "rotation"] = rotations(actor, name, angles)
    rod = ("Staff", "rotation")
    pos, tr[rod] = shaft(
        checked(data["staff"], 6),
        Rotation.from_quat(first[rod][0]),
        Rotation.from_quat(last[rod][0]),
    )
    body = blend(checked(data["hips"], 3), 0.54)
    origin = blend(checked(data["origin"], 3), 0.42)

    # Absorb the landing with both knees. Keep both ankles independent
    # of this upper-body movement once the heels reach the ground.
    brake = np.clip(U - LAND, 0, 20)
    dip = -0.121 * brake * (1 - brake / 20) ** 3
    for xyz in (body, origin, pos):
        xyz[:, 1] += dip
    tr["Hips", "translation"] = body * (100 / px)
    tr[ORIGIN, "translation"] = origin / px
    tr["Staff", "translation"] = pos / px

    for side in SIDES:
        arm(actor, tr, last, side, data[side.lower()])
    world = world_matrices(actor, tr)
    combat.lock_hand(actor, tr, world, px, "Right", STATION, rows=U >= TAKE)
    bind = actor.transforms()
    for side in SIDES:
        legs = stride(side, checked(data[side.lower()]["legs"], 8))
        level = Rotation.from_rotvec(SOLES[side]).as_matrix()
        place(actor, bind, world, px, side, legs, tr, level=level)
    for key, row in tr.items():
        if key != rod:
            row[0] = first[key][0]
        row[-1] = last[key][0]
    return tr


def split_step(name, time, tracks, mass, px):
    """Lift both moving feet with a ballistic arc, preserving sprite anchors."""
    n = np.searchsorted(U, LAND) + 1
    t = time[:-1]
    if name == DOWN:
        t = t[-1] - t[::-1]
    t = t[:n, None]
    route = mass[0] + (mass[n - 1] - mass[0]) * (t / t[-1])
    route[:, 1:2] += 0.5 * (9.81 * px) * t * (t[-1] - t)
    delta = (route - mass[:n]) / px
    result = {}
    for key, track in tracks.items():
        row = track.copy()
        node, kind = key
        if kind == "translation" and node in ("Hips", "Staff", ORIGIN):
            row[:n] += delta * (100 if node == "Hips" else 1)
        if name == DOWN:
            row = row[::-1]
        result[key] = np.vstack([row, row[-1]])
    return result


def build(src, dst):
    if src.resolve() == dst.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the input rig intact")
    if src.stem != "LittleJohn":
        raise ValueError("Use LittleJohn.glb after the guard pass")
    actor, doc = subset(src, ())
    clips = {c["name"]: c for c in doc["animations"]}
    _, first, _ = read_tracks(actor, clips[STAND])
    _, last, _ = read_tracks(actor, clips[WAIT])
    if first.keys() != last.keys() or any(
        (side + "Curl1", "rotation") not in first for side in SIDES
    ):
        raise ValueError("Expected the shared upright and two-handed guard")
    px = prop_scale(actor, src.stem)
    tracks = motion(actor, px, first, last)
    mass = center(actor, world_matrices(actor, tracks), px)

    def make(name, native):
        now = clock(name, native)
        return now, split_step(name, now, tracks, mass, px)

    replace_actions(
        actor,
        doc,
        dst,
        tuple(TICKS),
        make,
        loops=(),
        finish=lambda dest, model, data: pack(model, data, dest),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
