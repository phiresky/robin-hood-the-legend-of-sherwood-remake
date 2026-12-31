"""Release Robin's left hand and raise it to his face after a stunning hit."""

import argparse
import json
from functools import partial
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicHermiteSpline, PchipInterpolator
from scipy.spatial.transform import Rotation

import forest_combat as combat
import forest_relax as staff
import forest_stage
import forest_transfer as transfer
from forest_draw import pack
from forest_exchange import join
from forest_grasp import Arm
from forest_guard import GUARD
from forest_staff_length import HALF
from guard_restore_ik import arm
from guard_restore_playback import read_tracks
from halberd import prop_scale
from stock_playback import world_matrices

NAME = "BeingStunnedSword"
TICKS = np.array([0, 1, 2, 3, 14, 17, 19])
# The fourth sprite lasts eleven ticks. Keep the arm raised for the first
# part of the hold and give the rest to the return through frames 2 and 1.
MOVEMENT = np.array([0, 1, 2, 3, 6, 9, 14, 17, 19])
ORDER = [0, 1, 2, 3, 3, 3, 2, 1, 0]


def check_clock(extra):
    if (
        extra["actionId"] != 103
        or extra["actionDone"] != 5
        or extra["loop"]
        or extra["frames"] != [[int(t) - 1, 0, 0] for t in np.diff(TICKS)]
    ):
        raise ValueError("Unexpected stunned reaction clock or event")


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def curl(ticks):
    """Uncurl before the palm clears the shaft, then open again to catch it."""
    t = np.array([0.0, 0.51, 1.0, 2.0, 3.0, 6.0, 9.0, 10.65, 14.0, 17.0, 18.26, 19.0])
    bend = np.array(
        [1.0, 0.24, 0.4, 0.28, 0.37, 0.38, 0.38, 0.42, 0.28, 0.4, 0.18, 1.0]
    )
    slopes = PchipInterpolator(t, bend)(t, 1)
    slopes[[0, -1]] = 0
    return CubicHermiteSpline(t, bend, slopes)(ticks).clip(0, 1)


def release(actor, guard, tr, px, grip, *, ticks):
    combat.lock(actor, guard, tr, px, grip, sides=("Right",))
    # Recover the physical wrist rotation before changing the grip signal.
    # Otherwise uncurling the fingers would twist the palm as well.
    side = "Left"
    world = world_matrices(actor, tr)
    chain = Arm(actor, world, side, px)
    _, _, basis, _ = arm(actor, side, world, px)
    turn = Rotation.from_quat(tr["LeftCurl1", "rotation"])
    basis[:, -1] = basis[:, -1] @ turn.as_matrix()
    pose = (
        Rotation.from_matrix(basis.reshape(-1, 3, 3)).as_quat().reshape(len(ticks), 16)
    )
    staff.articulate(
        chain,
        tr,
        transfer.controls()[side],
        staff.controls()[side],
        pose,
        np.ones(len(ticks)),
        curl(ticks),
    )


def motion(stance, data):
    ticks = np.arange(TICKS[-1] * combat.STEPS + 1) / combat.STEPS
    tr = stance.motion(
        data,
        ORDER,
        ticks,
        settle=True,
        movement=MOVEMENT,
        hands=partial(release, ticks=ticks),
    )
    join(stance, tr, ticks, width=1)
    for key, values in tr.items():
        values[[0, -1]] = stance.first[key][0]
        values[14 * combat.STEPS] = values[2 * combat.STEPS]
        values[17 * combat.STEPS] = values[combat.STEPS]
    return ticks / 25, tr


def build(src, bank, dst):
    actor, doc, clips, actions = forest_stage.prepare(src, bank, dst, (NAME,))
    check_clock(actions[NAME][0])
    _, first, _ = read_tracks(actor, clips[GUARD])
    px = prop_scale(actor, "RobinHood")
    node = doc["nodes"][actor.names["Staff"]]
    (part,) = doc["meshes"][node["mesh"]]["primitives"]
    y = actor.get(part["attributes"]["POSITION"])[:, 1] * px
    if not np.allclose([y.min(), y.max()], [-HALF, HALF], atol=1e-4):
        raise ValueError("Fit the forest staff length before planting it in the stun")
    stance = combat.Stance(actor, first, px)
    times, tr = motion(stance, controls())
    binary = bytearray(actor.data)
    forest_stage.append(doc, binary, NAME, actions[NAME], times, tr, copied=[0, -1])
    pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("bank", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
