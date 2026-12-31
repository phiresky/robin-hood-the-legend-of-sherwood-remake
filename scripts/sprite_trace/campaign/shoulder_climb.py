"""Join the two synchronized shoulder climbs to the balance and walking loops.

The passenger and carrier face each other at a shared map position. Both
clips follow one six-pose path, played with different waits for each direction.
All distances for body and boot controls are measured in native pixels.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.spatial.transform import Rotation

import shoulder_reach as reach
from carryfit import subset
from forest_stage import samples
from forest_stance import SOLES, Leg, knee_direction
from guard_restore_ik import exp, transpose
from guard_restore_playback import read_tracks, write_tracks
from halberd import prop_scale
from leg_posture import orientation
from repair_cast import save
from shoulder_reach import arc
from shoulder_support import ANCHOR, HOLD, RIDE
from sprite_clock import game_keys
from stock_playback import world_matrices

UP = "ClimbingUpOnShoulders"
DOWN = "ClimbingDownFromShoulders"
BOOST = "TransitionHelpingClimbingUp"
LOWER = "TransitionHelpingClimbingDown"
ACTIONS = {"RobinHood": (RIDE, UP, DOWN), "LittleJohn": (HOLD, BOOST, LOWER)}
# Palm contact on the cape is tightest during the first push. Keep enough
# keys for the linear GLB playback between poses to clear the shoulder.
STEPS = 32
NATIVE = np.arange(6) * STEPS


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def initial(top, data, u, carrier):
    """The idle loop supplies the last key and all unchanged channels."""
    keys = {
        (node, kind): np.asarray(rows, dtype=float)
        for kind, group in data.items()
        for node, rows in group.items()
    }
    if keys.keys() - top.keys() or ANCHOR not in top:
        raise ValueError("Use the models with shoulder support loops")
    tracks = {}
    for key, values in top.items():
        last = values[0].astype(float)
        if key not in keys:
            tracks[key] = np.tile(last, (len(u), 1))
            continue
        rows = np.broadcast_to(keys[key], (2 if carrier else 5, len(last)))
        if carrier:
            # John braces in one pose through the first four sprite frames.
            rows = rows[[0, 0, 0, 0, 1]]
        tracks[key] = reach.curve(np.vstack((rows, last)), u, key[1] == "rotation")
    return tracks


def pivot(actor, tracks, world, node, parent, change):
    """Rotate a joint in world space with the parent fixed."""
    base = orientation(world[:, actor.names[parent]])
    old = orientation(world[:, actor.names[node]])
    tracks[node, "rotation"] = Rotation.from_matrix(
        transpose(base) @ change @ old
    ).as_quat()


def plant_carrier(actor, tracks, bind, world, px):
    """Keep the same footing from the first bend through the release."""
    for side, sign in (("Left", 1), ("Right", -1)):
        yaw = Rotation.from_euler("y", sign, degrees=True).as_matrix()
        leg = Leg(actor, bind, world, px, side)
        leg.place(
            tracks,
            [sign * 5.86 + 0.35, 6.18, -0.9],
            yaw,
            knee_direction(sign * 4),
        )


def brace(actor, tracks, bind, px, u):
    """Keep both of John's feet fixed and open the cupped hands in order."""
    world = world_matrices(actor, tracks)
    plant_carrier(actor, tracks, bind, world, px)
    open_arms = 5 * arc(u, 3, -0.88) + 7 * arc(u, 4, 0.83)
    t = np.clip((u - 3) / 0.48, 0, 1)
    split = 12 * t * (t - 1) * (1.36 - t)
    for side, sign in (("Left", 1), ("Right", -1)):
        lift = exp(np.outer(np.deg2rad(sign * split), [1, 0, 0]))
        swing = exp(np.outer(np.deg2rad(sign * open_arms), [0, 1, 0]))
        pivot(actor, tracks, world, side + "Arm", side + "Shoulder", lift @ swing)
    # Approach the outside of the right boot as the passenger straightens.
    t = np.clip(u - 4, 0, 1)
    close = exp(np.outer(np.deg2rad(-48 * t**4 * (1 - t)), [0, 1, 0]))
    pivot(
        actor, tracks, world_matrices(actor, tracks), "LeftHand", "LeftForeArm", close
    )
    tracks["Staff", "translation"][:, 2] -= 0.16 * arc(u, 3, -0.25) / px


def clearance(u, side):
    """Ankle XYZ, sole yaw/pitch/roll and knee heading between native poses."""
    offset = np.zeros((len(u), 7))
    if side == "Left":
        # Roll on the toe, swing past John's elbow and settle on the cape.
        offset[:, 1] = 0.392 * arc(u, 0, -0.071) - 0.185 * arc(u, 4, -0.085)
        offset[:, :3] += np.outer(arc(u, 3, -0.16), [1.35, 4.8, -1.7])
        # Follow the slope of the cape as John's right hand closes around
        # the ankle. The sole stays on the cloth throughout the last step.
        close = np.clip(u - 4, 0, 1) ** 8 * arc(u, 4)
        offset[:, :2] += np.outer(close, [-0.92, 0.6256])
    else:
        # Lift the toe over the palms before advancing. Poses 2 and 3
        # share a fixed contact while the knee extends under load.
        offset[:, 1] = 4.4 * arc(u, 1, -0.28) - 0.237 * arc(u, 4, 0.09)
        offset[:, 2] = -1.5 * arc(u, 1, -0.28)
        # Lead with the knee round the head. Delay the forward swing of
        # the heel, then brake before the foot lands on the shoulder.
        t = np.clip(u - 3, 0, 1)
        v = 2 * t - 1
        lift = np.array([-1.65, 8.5, -6.75, 12.5, -3.5, 0, 2]) + np.outer(
            v, [-0.1945, 2.467, -4.392, 4, 13.04, 0, 2.48]
        )
        lift[:, 4] += 5.12 * v**2
        offset += lift * (arc(u, 3) * (1 - 0.88 * t**6))[:, None]
    return offset


def step(actor, tracks, bind, world, data, px, u):
    for side, keys in data.items():
        goal = reach.curve(keys, u) + clearance(u, side)
        sole = Rotation.from_rotvec(SOLES[side][0]).as_matrix()
        rotation = Rotation.from_euler("YXZ", goal[:, 3:6], degrees=True).as_matrix()
        key = side + "Foot", "rotation"
        swing = Rotation.from_quat(tracks[key])
        leg = Leg(actor, bind, world, px, side)
        leg.place(tracks, goal[:, :3], rotation @ sole, knee_direction(goal[:, 6]))
        # Let both ankles relax during the initial pull, away from contact.
        planted = Rotation.from_quat(tracks[key])
        toward = (planted.inv() * swing).as_rotvec()
        weight = np.minimum(1, arc(u, 1, -0.28))
        tracks[key] = (
            planted * Rotation.from_rotvec(toward * weight[:, None])
        ).as_quat()


def stowed(tracks, keys, u):
    """Small attachment corrections between poses, in each prop's parent space."""
    rows = np.asarray(keys, dtype=float)
    delta = CubicSpline(rows[:, 0], rows[:, 1:], bc_type="natural")(u)
    for i, name in enumerate(("Staff", "Quiver mount")):
        change = delta[:, i * 6 : (i + 1) * 6]
        tracks[name, "translation"] += change[:, :3]
        key = name, "rotation"
        old = Rotation.from_quat(tracks[key])
        tracks[key] = (Rotation.from_rotvec(change[:, 3:]) * old).as_quat()


def climb(actor, tracks, bind, data, px, u):
    # Keep the chest behind John's crown during the pull, then travel up
    # and over. The quiver already follows the spine, the staff is a root.
    shift = np.outer(arc(u, 1, -0.28), [-0.88, 0, -0.16])
    shift[:, 2] -= 4.87 * arc(u, 1, 0.47)
    shift += np.outer(arc(u, 3, -0.22), [0, 1.72, -2.35])
    tracks["Hips", "translation"] += shift * (100 / px)
    tracks["Staff", "translation"] += shift / px
    world = world_matrices(actor, tracks)
    step(actor, tracks, bind, world, data["steps"], px, u)
    reach.plant(actor, tracks, bind, world, data["palms"], px, u, NATIVE)
    stowed(tracks, data["gear"], u)


def path(actor, top, bank, px, data):
    u = np.arange(NATIVE[-1] + 1) / STEPS
    carrier = bank == "LittleJohn"
    tracks = initial(top, data["carrier" if carrier else "climber"], u, carrier)
    if carrier:
        brace(actor, tracks, actor.transforms(), px, u)
    else:
        climb(actor, tracks, actor.transforms(), data, px, u)
    # Preserve the shared idle pose bit for bit at both clip boundaries.
    for key, values in tracks.items():
        values[-1] = top[key][0]
    return tracks


def motion(action, native):
    """Traverse the same arc in both directions on each action's own clock."""
    down = action in (DOWN, LOWER)
    if action not in (UP, BOOST, DOWN, LOWER) or len(native) != (8 if down else 7):
        raise ValueError(f"Unexpected climb timing for {action}")
    # Ease the release of each contact. The fast spring from hands to
    # shoulders needs most of its interval for the actual movement.
    u = np.arange(STEPS, dtype=float) / STEPS
    smooth = np.arccos(1 - 2 * u) / np.pi
    times = []
    for i in range(5):
        phase = 4 - i if down else i
        amount = 0.24 if phase == 3 else 0.51
        f = u + amount * (smooth - u)
        times.append(native[i] + (native[i + 1] - native[i]) * f)
    times.append(native[5:])
    order = np.arange(NATIVE[-1] + 1)
    if down:
        order = order[::-1]
    # The descent has a second identical pose before the closing key.
    order = np.r_[order, np.repeat(order[-1], len(native) - 6)]
    return np.concatenate(times).astype("<f4"), order


def replace(actor, doc, binary, clip, tracks):
    old, source, modes = read_tracks(actor, clip)
    extra = clip["extras"]
    if extra["loop"] or set(source) - tracks.keys():
        raise ValueError(f"Unexpected climb tracks for {clip['name']}")
    if any(
        mode != "LINEAR"
        and not (
            mode == "STEP"
            and key == ("SpriteFloor", "scale")
            and np.all(tracks[key] == source[key][0])
        )
        for key, mode in modes.items()
    ):
        raise ValueError("Use smooth climb animation inputs")
    native = old[game_keys(extra, old)]
    times, order = motion(clip["name"], native)
    if not np.array_equal(times[game_keys(extra, times)], native):
        raise ValueError("Changed a native climb time")
    rows = {
        key: samples(values[order], key[1], len(times), copied=order == NATIVE[-1])
        for key, values in tracks.items()
    }
    write_tracks(actor, doc, binary, clip, old, source, times, rows)


def build(src, dst):
    if src.resolve() == dst.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the unmodified model")
    if src.stem not in ACTIONS:
        raise ValueError("Use LittleJohn.glb or RobinHood.glb")
    actor, doc = subset(src, ())
    clips = {c["name"]: c for c in doc["animations"]}
    idle, up, down = ACTIONS[src.stem]
    _, top, _ = read_tracks(actor, clips[idle])
    tracks = path(actor, top, src.stem, prop_scale(actor, src.stem), controls())
    binary = bytearray(actor.data)
    for name in (up, down):
        replace(actor, doc, binary, clips[name], tracks)
    save(dst, doc, binary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
