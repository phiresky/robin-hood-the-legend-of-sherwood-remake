"""Carry Robin's bow through the handspring and into the loading pose.

The right palm takes the weight while the left clears the legs with
the bow. The case and shoulder offsets settle into the loading rig as
the body turns. The arrow remains in the quiver until the next clip.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.spatial.transform import Rotation

import forest_bow_fall as hit
import forest_fall as fall
import forest_rise as rise
from forest_combat import checked
from forest_load import LOAD
from skin import skin_rows

RISE = "StandingUpBow"
ACTIONS = {RISE: (117, rise.ARMED_FRAMES)}
TAKEOFF = rise.TAKEOFF + 1
LANDING = rise.LANDING + 1
END = rise.END + 1


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def settle(rows):
    steps = rows["steps"]
    times = np.arange(END * steps + 1) / steps
    values = checked(rows["settle"], times.shape)
    if values[0] != 0 or values[-1] != 1 or np.any(np.diff(values) < 0):
        raise ValueError("The loading grip must settle once from 0 to 1")
    return PchipInterpolator(times, values, extrapolate=False)


def loading_pose(actor, rows, ready):
    blend = settle(rows)

    def approach(tr, ticks):
        u = blend(ticks)[:, None]
        for key, values in ready.items():
            name, channel = key
            if name in ("LeftShoulder", "RightShoulder") and channel == "translation":
                source = actor.nodes[actor.names[name]].translation
            elif name in ("Quiver mount", "RightGrasp") or name.startswith("RightCurl"):
                if key not in tr:
                    continue
                source = tr[key]
            else:
                continue
            if channel == "translation":
                tr[key] = source + u * (values[0] - source)
            elif channel == "rotation":
                start = Rotation.from_quat(source)
                turn = start.inv() * Rotation.from_quat(values[0])
                tr[key] = (start * Rotation.from_rotvec(u * turn.as_rotvec())).as_quat()

    return approach


def motions(actor, first, px, data, rest, ready):
    rows = data[RISE]
    skin = skin_rows(actor, np.arange(len(actor.v)))
    height = rise.flight(rows, TAKEOFF, LANDING, rows["steps"])
    extra = np.r_[np.arange(0, 3 * 48), np.arange(11 * 48, 19 * 48)] / 48
    t, tr = fall.sample(
        actor,
        first,
        px,
        skin,
        rise.armed_path(rows, external_staff=False),
        END,
        bow_grip=hit.bow_grip(actor, ready),
        setup=loading_pose(actor, rows, ready),
        altitude=height,
        extra_ticks=extra,
        support=rise.support,
    )
    # The fall has no shoulder translation tracks. Its first pose here must
    # preserve the bind translations before the loading offsets take effect.
    start = dict(rest)
    for name in ("LeftShoulder", "RightShoulder"):
        start[name, "translation"] = np.asarray(
            actor.nodes[actor.names[name]].translation
        )[None]
    rise.match_rest(tr, start)
    return {RISE: (t, tr)}


def build(src, bank, dst):
    fall.append_falls(
        src, bank, dst, ACTIONS, motions, controls(), references=(hit.REST, LOAD)
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("bank", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
