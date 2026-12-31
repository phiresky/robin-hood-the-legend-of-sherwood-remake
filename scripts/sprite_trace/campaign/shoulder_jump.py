"""Fit Robin's two shoulder launches and the following airborne poses.

Stand on the same moving cape as the balance loop. During the crouch
John withdraws his hands and straightens on an independent clock. At
release the actor changes position in the world. Continue toward the
first free-flight pose, including its staff and quiver, in carrier space.
"""

import argparse
import json
from itertools import pairwise
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.spatial.transform import Rotation

import forest_flight as flight
import shoulder_ready as ready
from carryfit import subset
from forest_stage import samples, translated
from forest_stance import SOLES, Leg, knee_direction
from guard_restore_playback import read_tracks, write_tracks
from halberd import prop_scale
from repair_cast import save
from shoulder_climb import pivot
from shoulder_reach import arc, curve
from shoulder_support import ANCHOR, RIDE
from sprite_clock import game_keys
from stock_playback import world_matrices

UP = "TransitionWaitingOnShouldersJumpingUp"
LONG = "TransitionWaitingOnShouldersJumpingLong"
ACTIONS = {UP: flight.UP, LONG: flight.LONG}
FLOOR = "SpriteFloor", "scale"
STEPS = 20


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def rows(data, start, count):
    """Supply static channels from the first supported pose."""
    tracks = {key: np.tile(v[0].astype(float), (count, 1)) for key, v in start.items()}
    for kind, group in data.items():
        for name, values in group.items():
            key = name, kind
            v = np.asarray(values, dtype=float)
            if key not in tracks or v.shape != tracks[key].shape:
                raise ValueError(f"Unexpected shoulder jump controls for {key}")
            tracks[key] = v
    return tracks


def contact_clock(name, native):
    """Use John's actual sample times until the last planted pose."""
    ticks = [0, 2, 5, 9, 11] if name == UP else [0, 2, 5, 6, 7]
    if (
        name not in ACTIONS
        or len(native) != len(ticks)
        or not np.allclose(native, np.array(ticks) / 25)
    ):
        raise ValueError(f"Unexpected shoulder jump waits for {name}")
    if ready.STEPS != STEPS:
        raise ValueError("Check shoulder contact on the new carrier clock")
    f = ready.phase(STEPS)
    # The carrier finishes his movement at tick seven. Robin either
    # springs forward one tick earlier or stands up for two more ticks.
    early = [a + (b - a) * f for a, b in pairwise(native[:3])]
    both = native[2] + (float(np.float32(0.28)) - native[2]) * f
    if name == UP:
        late = np.r_[both, np.linspace(0.28, native[3], STEPS + 1)]
    else:
        late = np.r_[both[: STEPS // 2], native[3]]
    now = np.concatenate([*early, late])
    u = np.r_[np.arange(2 * STEPS) / STEPS, np.linspace(2, 3, len(late))]
    return now, u


def plant(actor, tracks, data, px, u, long):
    """Place heels and toes on the cape even while the shoulders rise."""
    bind = actor.transforms()
    world = world_matrices(actor, tracks)
    surface = np.asarray(data["surface"])
    lift = CubicSpline(surface[:, 0], surface[:, 1:], bc_type="natural")(
        np.arange(len(u))
    )
    for i, side in enumerate(("Left", "Right")):
        target = curve(data["legs"][side], u)
        target[:, 1] += lift[:, i]
        if side == "Right":
            # Keep the inner toe behind the collar as the heel turns out.
            target[:, 2] -= 0.2 * arc(u / 0.75, 0, -0.8)
            # The cape slopes steeply here. Follow the lateral component
            # of the shoulder normal as the heel turns.
            shift = data["rightHeel"]
            target[: len(shift), 0] += shift
        foot = Rotation.from_euler("YXZ", target[:, 3:6], degrees=True).as_matrix()
        sole = Rotation.from_rotvec(SOLES[side][0]).as_matrix()
        leg = Leg(actor, bind, world, px, side)
        leg.place(tracks, target[:, :3], foot @ sole, knee_direction(target[:, 6]))
        toe = side + "ToeBase"
        local = actor.nodes[actor.names[toe]].rotation or [0, 0, 0, 1]
        tracks[toe, "rotation"] = np.tile(local, (len(u), 1))
    if long:
        # The left hand sweeps between both knees.
        v = 2 * np.clip(u - 1, 0, 1) - 1
        delta = np.outer(arc(u, 1), [-18, -3, 13]) + np.outer(
            arc(u, 1) * v, [-4, -4, 12]
        )
        pivot(
            actor,
            tracks,
            world,
            "LeftArm",
            "LeftShoulder",
            Rotation.from_rotvec(delta, degrees=True).as_matrix(),
        )
    else:
        tracks["Staff", "translation"] += (
            np.outer(arc(u, 0, -0.22), [-0.225, 0.115, 0])
            + np.outer(arc(u, 2, 0.61), [0, 0, -0.24])
        ) / px


def extend(actor, tail, goal, px, long):
    """Raise the trailing boot clear of the head and the opposing staff."""
    phase = np.arange(STEPS + 1) / STEPS
    # Accelerate upward out of the upright spring. The forward launch
    # starts in a held crouch and eases into a running stride.
    if long:
        u = 0.3 * phase + 0.7 * phase**2 * (3 - 2 * phase)
    else:
        u = phase * (0.45 + 0.55 * phase)
    # These are distances from John's origin to the first free pose. The
    # sprite origin travels with Robin when the game changes jump orders.
    # Leave space for the ends of the staves to pass one another during
    # the first stride after the order change.
    offset = np.array([0, 69.25, 10] if long else [0, 70, 6]) / px
    tracks = {}
    for key, v in tail.items():
        end = translated(key, goal[key][:1], offset)
        tracks[key] = curve(np.vstack([v[-1], end]), u, key[1] == "rotation")
    world = world_matrices(actor, tracks)
    if long:
        # Let the right heel rise before threading it past John's staff.
        away = arc(u, 0, -0.8) * (1 - u) ** 8
        delta = np.outer(arc(u, 0, -0.55), [-3, 0, 6])
        delta[:, 2] -= 12.8 * away
        turn = Rotation.from_rotvec(delta, degrees=True).as_matrix()
        pivot(actor, tracks, world, "RightUpLeg", "Hips", turn)
        rise = np.outer(arc(u, 0, -0.2), [0, 3.1, -0.3]) / px
        tracks["Hips", "translation"] += 100 * rise
        flight.stow(actor, tracks, [0, STEPS], u)
        tracks["Staff", "translation"] += np.outer(arc(u, 0), [0, 0.09, -0.09]) / px
    else:
        for side, angle in (("Left", 1.0), ("Right", -6.0)):
            turn = Rotation.from_euler(
                "z", angle * arc(u, 0, 0.68)[:, None], degrees=True
            ).as_matrix()
            pivot(actor, tracks, world, side + "UpLeg", "Hips", turn)
    return tracks


def launch(actor, top, name, native, data, air, px):
    now, u = contact_clock(name, native)
    keys = rows(data["tracks"], top, 3)
    tracks = {
        key: curve(np.vstack((top[key][0], v)), u, key[1] == "rotation")
        for key, v in keys.items()
    }
    long = name == LONG
    plant(actor, tracks, data, px, u, long)
    if long:
        # A second tick of the same crouch rides the rising cape. Use a
        # shared binary displacement for the rig, marker and loose staff.
        hold = 2 * STEPS
        shift = tracks[ANCHOR][-1] - tracks[ANCHOR][hold]
        for key, values in tracks.items():
            values[-1] = translated(key, values[hold], shift)
    release = extend(actor, tracks, air, px, long)
    for key, v in tracks.items():
        v[0] = top[key][0]
        tracks[key] = np.vstack([v, release[key][1:]])
    return np.r_[now, np.linspace(native[3], native[4], STEPS + 1)[1:]], tracks


def build(src, dst):
    if src.resolve() == dst.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the unmodified model")
    if src.stem != "RobinHood":
        raise ValueError("Use RobinHood.glb after the shoulder climb pass")
    actor, doc = subset(src, ())
    clips = {c["name"]: c for c in doc["animations"]}
    _, top, _ = read_tracks(actor, clips[RIDE])
    if ANCHOR not in top or np.any(top[FLOOR]):
        raise ValueError("Use the registered shoulder balance pose")
    data = controls()
    air = rows(data["flight"], top, 6)
    px = prop_scale(actor, src.stem)
    binary = bytearray(actor.data)
    for name in (*ACTIONS, *ACTIONS.values()):
        clip = clips[name]
        old, source, modes = read_tracks(actor, clip)
        extra = clip["extras"]
        if (
            extra["loop"]
            or ANCHOR in source
            or source.keys() != top.keys() - {ANCHOR}
            or np.any(source[FLOOR])
        ):
            raise ValueError(f"Unexpected jump tracks for {name}")
        if any(m != ("STEP" if k == FLOOR else "LINEAR") for k, m in modes.items()):
            raise ValueError(f"Unexpected jump interpolation for {name}")
        native = old[game_keys(extra, old)].astype(float)
        if name in ACTIONS:
            goal = {key: v[1:] if name == LONG else v for key, v in air.items()}
            now, tracks = launch(actor, top, name, native, data[name], goal, px)
        else:
            now, tracks = flight.airborne(actor, air, name, native)
        now = np.asarray(now, dtype="<f4")
        indices = game_keys(extra, now)
        if not np.array_equal(now[indices], native) or (np.diff(now) <= 0).any():
            raise ValueError(f"Changed a native time in {name}")
        copied = [0] if name in ACTIONS else slice(0)
        values = {
            k: samples(v, k[1], len(now), copied=copied) for k, v in tracks.items()
        }
        write_tracks(actor, doc, binary, clip, old, source, now, values)
    save(dst, doc, binary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
