"""Fencing stance, lateral cuts and circular sweeps for the town disguise."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator
from scipy.spatial.transform import Rotation

import forest_stage
from forest_draw import pack
from halberd import prop_scale
from leg_posture import orientation
from skin import skin_rows
from stock_playback import world_matrices
from town_pose import ORIGIN, controls, place, template, tracks

GUARD = "WaitingSword"
SIDE = ("StrikingRightSword", "StrikingLeftSword")
ROUND = ("StrikingRoundRightSword", "StrikingRoundLeftSword")
TWINS = {
    "StrikingSemiroundRightSword": ROUND[0],
    "StrikingSemiroundLeftSword": ROUND[1],
}
ACTIONS = {GUARD: 54, **dict(zip((*SIDE, *ROUND, *TWINS), range(69, 75), strict=True))}
CLOCKS = {
    GUARD: np.array([0, 7, 10, 13, 29, 34, 39]),
    **dict.fromkeys(SIDE, np.array([0, 1, 3, 6, 8, 10, 13])),
    **dict.fromkeys((*ROUND, *TWINS), np.array([0, 1, 3, 5, 7, 9, 11, 13, 16, 18, 20])),
}
GRIP = 0.55
STEPS = 12


def check_clock(name, extra):
    frames = [[int(delay) - 1, 0, 0] for delay in np.diff(CLOCKS[name])]
    if name in ROUND or name in TWINS:
        frames[3][2] = 172
    if (
        extra["actionId"] != ACTIONS[name]
        or extra["actionDone"] != (3 if name in SIDE else 5)
        or extra["loop"] != (name == GUARD)
        or extra["frames"] != frames
    ):
        raise ValueError(f"Unexpected town sword clock or cue for {name}")


def load():
    data = json.loads(Path(__file__).with_suffix(".json").read_bytes())
    rows = controls(data["poses"], len(data["poses"]["hips"]))
    # The sword stays in the same socket throughout. Its position and
    # orientation are derived from the animated palm at each sample.
    roll = np.asarray(data["hand"], dtype=float)
    if roll.shape != (4,) or not np.isclose(np.linalg.norm(roll), 1.0, atol=1e-6):
        raise ValueError("Invalid right-hand socket")
    routes = {}
    for name in (GUARD, *SIDE, *ROUND):
        knots, ids = np.asarray(data["routes"][name], dtype=float).T
        end = 3 if name == GUARD else len(CLOCKS[name]) - 1
        if (
            knots[0] != 0
            or knots[-1] != end
            or not np.all(np.diff(knots) > 0)
            or not np.isin(np.arange(end + 1), knots).all()
            or not np.isin(ids, np.arange(len(rows))).all()
        ):
            raise ValueError(f"Invalid town sword pose index for {name}")
        routes[name] = knots, rows[ids.astype(int)]
    return Rotation.from_quat(roll), routes


def samples(name, route):
    """Sample through the original drawings, including the return to guard."""
    x, y = route
    clock = CLOCKS[name]
    if name == GUARD:
        ticks = np.arange(clock[-1] + 1)
        sweep = PchipInterpolator(
            np.r_[clock[-2] - clock[-1], clock, clock[-1] + clock[1]],
            [1, 0, 1, 2, 3, 2, 1, 0, 1],
        )
    else:
        phase = np.arange(STEPS) / STEPS
        intervals = clock[:-1, None] + np.diff(clock)[:, None] * phase
        ticks = np.r_[intervals.ravel(), clock[-1]]
        sweep = PchipInterpolator(clock, np.arange(len(clock)))
    return ticks, CubicSpline(x, y, bc_type="natural")(sweep(ticks))


def outfit(actor, tr, socket, px):
    """Carry the scabbard on the pelvis and the bow and quiver on the back."""
    world = world_matrices(actor, tr)
    bind = actor.transforms()
    for parent, items in (
        ("Spine", ("Bow", "Upper string", "Lower string", "Quiver")),
        ("Hips", ("Scabbard",)),
    ):
        i = actor.names[parent]
        delta = Rotation.from_matrix(orientation(world[:, i]) @ orientation(bind[i]).T)
        for part in items:
            p, q = (part, "translation"), (part, "rotation")
            tr[p] = world[:, i, :3, 3] + delta.apply(tr[p])
            tr[q] = (delta * Rotation.from_quat(tr[q])).as_quat()
    hand = orientation(world[:, actor.names["RightHand"]])
    blade = Rotation.from_matrix(hand) * socket
    grip = world[:, actor.names["RightGrasp"], :3, 3]
    tr["Sword", "rotation"] = blade.as_quat()
    tr["Sword", "translation"] = grip - blade.apply([0.0, GRIP / px, 0.0])


def build(src, dst):
    actor, doc, clips, sources = forest_stage.prepare(src, src, dst, ACTIONS)
    if "Town hood" not in actor.names or ORIGIN not in actor.names:
        raise ValueError("Expected the town disguise with a sprite origin")
    for name in ACTIONS:
        check_clock(name, sources[name][0])
    first = template(actor, clips)
    px = prop_scale(actor, "RobinTown")
    skin = skin_rows(actor, np.arange(len(actor.v)))
    socket, routes = load()
    binary = bytearray(actor.data)
    order = [clip["name"] for clip in doc["animations"]]
    doc["animations"] = [c for c in doc["animations"] if c["name"] not in ACTIONS]
    for name in ACTIONS:
        if name in TWINS:
            # The game changes the heading during drawing five. Both arcs
            # use the same local stroke and keep their separate action IDs.
            source = TWINS[name]
            forest_stage.share(doc, name, sources[name], clips[source], sources[source])
            continue
        ticks, row = samples(name, routes[name])
        row[:, -2:] = np.clip(row[:, -2:], 0, 1)
        tr = tracks(actor, first, px, row)
        outfit(actor, tr, socket, px)
        place(actor, tr, px, skin, row[:, :2])
        forest_stage.append(doc, binary, name, sources[name], ticks / 25, tr)
        clips[name] = doc["animations"][-1]
    doc["animations"].sort(key=lambda clip: order.index(clip["name"]))
    if [clip["name"] for clip in doc["animations"]] != order:
        raise ValueError("Changed the town action list")
    pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
