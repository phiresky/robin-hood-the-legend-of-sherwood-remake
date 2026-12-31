"""Plant Robin's running steps and ease into the upright walk.

Coordinates use native pixels. The hip carries the other roots, including the
staff and the bow. A separate adjustment registers the projected pose without
shifting the body off its footing in a 3D viewer.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from carryfit import subset
from forest_draw import pack
from forest_pack import BOW, RUN, SLOWER, samples
from forest_stage import samples as track_samples
from forest_stance import SOLES, Leg, knee_direction
from guard_restore_playback import read_tracks
from halberd import prop_scale
from leg_posture import orientation
from repair_cast import append_track
from sprite_clock import game_keys
from sprite_origin import NAME as ORIGIN
from stock_playback import world_matrices

SIDES = ("Left", "Right")
ROOTS = ("Hips", "Staff", *BOW)


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def check_clock(name, extras, times):
    """The stance positions include each advance exactly once, even on holds."""
    run = name == RUN
    distance = [7] * 16 if run else [7, 7, 7, 6, 5, 4]
    rate = np.arange(65) if run else np.r_[0:4, 4:37:2, 40]
    if (
        extras["loop"] != run
        or [f[1] for f in extras["frames"]] != distance
        or len(times) != len(rate)
        or not np.allclose(times, rate / 100, rtol=0, atol=1e-6)
        or not np.array_equal(game_keys(extras, times), samples(name))
    ):
        raise ValueError(f"Unexpected {name} clock or travel. Use the smooth preview")


def rows(name, data):
    last = samples(name)[-1]
    if len(data) != last:
        raise ValueError(f"{name} needs {last} poses before its closing key")
    blocks = []
    for i, (k, hip, registration, left, right) in enumerate(data):
        if k != i or [len(part) for part in (hip, registration, left, right)] != [
            3,
            3,
            8,
            8,
        ]:
            raise ValueError(f"Bad {name} control at sample {i}")
        blocks.append([*hip, *registration, *left, *right])
    x = np.asarray(blocks, dtype=float)
    if not np.isfinite(x).all():
        raise ValueError(f"Nonfinite {name} controls")
    return np.vstack([x, x[0 if name == RUN else -1]])


def place(actor, bind, world, px, side, values, out, *, level=None):
    """Solve both links with a knee pole and flex the ball of the foot."""
    if level is None:
        level = Rotation.from_rotvec(SOLES[side][0]).as_matrix()
    boot = Rotation.from_rotvec(values[:, 3:6], degrees=True).as_matrix() @ level
    leg = Leg(actor, bind, world, px, side)
    leg.place(out, values[:, :3], boot, knee_direction(values[:, 6]))
    foot = orientation(bind[actor.names[side + "Foot"]])
    toe = orientation(bind[actor.names[side + "ToeBase"]])
    bend = Rotation.from_euler("x", -values[:, 7:8], degrees=True).as_matrix()
    local = foot.T @ level.T @ bend @ level @ toe
    out[side + "ToeBase", "rotation"] = Rotation.from_matrix(local).as_quat()


def slow_join(out, source, run):
    """Match the running start and the two copies of the walk pose exactly."""
    # The walk uses a different twist at the knee. Spread only that residual
    # rotation over the last 100 ms before the held walking pose.
    phase = np.arange(5) / 5
    blend = phase**2 * (3 - 2 * phase)
    for key, values in out.items():
        values[0] = run[key][0]
        if key[1] == "rotation":
            current = Rotation.from_quat(values[-2])
            goal = Rotation.from_quat(source[key][-2])
            residual = (current.inv() * goal).as_rotvec()
            correction = Rotation.from_rotvec(np.outer(blend, residual))
            values[-7:-2] = (Rotation.from_quat(values[-7:-2]) * correction).as_quat()
        values[-2:] = source[key][-2:]


def fit(actor, source, px, x, run=None):
    if any((n, "translation") not in source for n in ROOTS):
        raise ValueError("Expected the upright rig with staff, bow and strings")
    delta = x[:, :3] / px
    out = {}
    for node in ROOTS:
        key = node, "translation"
        out[key] = source[key] + delta * (100 if node == "Hips" else 1)
    origin = ORIGIN, "translation"
    out[origin] = source.get(origin, 0) + delta + x[:, 3:6] / px
    world = world_matrices(actor, source | out)
    bind = actor.transforms()
    for side, part in zip(SIDES, (x[:, 6:14], x[:, 14:]), strict=True):
        place(actor, bind, world, px, side, part, out)
    if run is not None:
        slow_join(out, source, run)
    return out


def build(src, dst):
    if src.resolve() == dst.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the input rig intact")
    actor, doc = subset(src, ())
    extras = doc["asset"].setdefault("extras", {})
    if extras.get("forestPack") != 1 or "forestGait" in extras:
        raise ValueError("Start with the upright bow pass before the running fit")
    clips = {clip["name"]: clip for clip in doc["animations"]}
    px = prop_scale(actor, "RobinHood")
    data = controls()
    binary = bytearray(actor.data)
    run = None
    for name in (RUN, SLOWER):
        clip = clips[name]
        times, source, mode = read_tracks(actor, clip)
        check_clock(name, clip["extras"], times)
        x = rows(name, data[name])
        if set(mode.values()) != {"LINEAR"}:
            raise ValueError(f"Expected smooth {name} tracks")
        changed = fit(actor, source, px, x, run)
        for key, values in changed.items():
            node, kind = key
            copied = [-2, -1, 0] if name == SLOWER else slice(0)
            track = track_samples(values, kind, len(times), copied)
            append_track(doc, binary, clip, (actor.names[node], kind), track)
        if name == RUN:
            run = changed
    extras["forestGait"] = 1
    pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
