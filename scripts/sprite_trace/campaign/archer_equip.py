"""Equip the Archer's longbow for close guard or for the start of loading."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator
from scripts.third_person.actors import variant_names

import archer_falls as falls
import archer_forward as forward
import archer_rise as rise
import archer_stance as stance
import forest_stage
from forest_draw import pack
from forest_fall import check_clock, grounded
from guard_restore_playback import read_tracks
from halberd import prop_scale
from skin import skin_rows
from sprite_clock import game_keys

GUARD = "TransitionRaisingSword"
LOWER = "TransitionLoweringSword"
EQUIP = "TransitionEquipBow"
UNEQUIP = "TransitionUnequipBow"
ACTIONS = {
    GUARD: (52, [[1, 0, 0], [1, 0, 0], [0, 0, 159]]),
    LOWER: (53, [[0, 0, 0], [1, 0, 0], [1, 0, 159]]),
    EQUIP: (85, [[1, 0, 0], [1, 0, 0], [1, 0, 159], [1, 0, 0], [0, 0, 0]]),
    UNEQUIP: (86, [[0, 0, 0], [1, 0, 0], [1, 0, 150], [0, 0, 0], [0, 0, 0]]),
}
ROUTES = {GUARD: (LOWER, rise.GUARD), EQUIP: (UNEQUIP, rise.DRAW)}


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def rows(record):
    """The opening drawing is common to both movements."""
    data = record.copy()
    times = np.asarray(data.pop("ticks"), dtype=float)
    if (
        times.ndim != 1
        or len(times) < 2
        or times[0] != 0
        or times[-1] != 2
        or not np.isfinite(times).all()
        or np.any(np.diff(times) <= 0)
    ):
        raise ValueError("Invalid Archer equip times")
    body, fingers = forward.rows(data, len(times))
    if not np.all(fingers[:, 0] == 1):
        raise ValueError("The opening pose must hold the bow in the left hand")
    return times, body, fingers


def hands(name, t):
    """Hand placement over the first two ticks, before the shared recovery drawings."""
    if name == GUARD:
        stations, holds, (thumb, distance) = rise.transfer(20.0 + 1.5 * t)
        # Match the looser resting thumb while the palm is still at the belt.
        thumb += np.maximum(0.0, 1.0 - t) * (0.232 - 0.17)
        return stations, holds, (thumb, distance)
    if name != EQUIP:
        raise ValueError("Expected the forward equip movement")
    left = falls.GRIP + (-0.81 - falls.GRIP) * t / 2
    return np.c_[left, t * 0], np.c_[np.ones_like(t), t * 0], None


def opening(actor, first, px, skin, name, record):
    times, body, fingers = rows(record)
    curve = CubicSpline(times, body, bc_type="natural", extrapolate=False)
    flex = PchipInterpolator(times, fingers, extrapolate=False)

    def evaluate(t):
        stations, holds, take = hands(name, t)
        return stance.pose(
            actor,
            first,
            px,
            skin,
            curve(t),
            flex(t),
            stations,
            holds,
            support=falls.support,
            transfer=take,
        )

    return grounded(
        actor,
        px,
        skin,
        2,
        evaluate,
        forward.string_samples(curve, px),
        support=falls.support,
    )


def clock(name):
    return np.r_[0, np.cumsum([1 + v[0] for v in ACTIONS[name][1]])]


def join(actor, clip, name, lead, tracks):
    """Copy the matching end of the recovery, including its fractional samples."""
    times, tail, modes = read_tracks(actor, clip)
    keys = game_keys(clip["extras"], times)[7:-1]
    expected = clock(name)[1:-1]
    if (
        len(keys) != len(expected)
        or set(tracks) != set(tail)
        or set(modes.values()) != {"LINEAR"}
    ):
        raise ValueError(f"Unexpected tracks in the recovery for {name}")
    if not np.allclose(
        (times[keys] - times[keys[0]]) * 25, expected - 2.0, atol=0.00001, rtol=0.0
    ):
        raise ValueError(f"The recovery for {name} has a different cadence")
    span = slice(keys[0], keys[-1] + 1)
    ticks = np.r_[lead[:-1], np.interp(times[span], times[keys], expected)]
    values = {k: np.concatenate((v[:-1], tail[k][span])) for k, v in tracks.items()}
    return ticks, values, len(lead) - 1


def timed(name, reverse, ticks, tracks, split):
    """Reverse the path on the lowering clip's own clock and hold its final drawing."""
    target = clock(name)
    if reverse:
        # The return is quicker at some poses. Ease the playback rate
        # through all the original timestamps in the opposite order.
        curve = PchipInterpolator(
            np.arange(len(target) - 1) * 2, target[-2::-1], extrapolate=False
        )
        t = curve(ticks)[::-1]
        t[0] = 0.0
        t[-1] = target[-2]
        order = np.arange(len(t))[::-1]
    else:
        t = ticks
        order = np.arange(len(t))
    order = np.r_[order, order[-1]]
    copy = np.flatnonzero((order >= split) | (order == 0))
    return np.r_[t, target[-1]], {key: v[order] for key, v in tracks.items()}, copy


def motions(actor, clips, px, records):
    if set(records) != set(ROUTES):
        raise ValueError("Expected two Archer equip paths")
    first = forward.template(actor, clips)
    skin = skin_rows(actor, np.arange(len(actor.v)))
    paths = {}
    shared = None
    for name, (other, recovery) in ROUTES.items():
        lead, tracks = opening(actor, first, px, skin, name, records[name])
        if shared is None:
            shared = tracks
        else:
            for k, v in tracks.items():
                if not np.allclose(v[0], shared[k][0], atol=2.0e-6, rtol=0.0):
                    raise ValueError(
                        f"Equip actions disagree at the first pose for {k}"
                    )
                v[0] = shared[k][0]
        path = join(actor, clips[recovery], name, lead, tracks)
        paths[name] = timed(name, False, *path)
        paths[other] = timed(other, True, *path)
    return paths


def build(src, dst):
    actor, doc, clips, sources = forest_stage.prepare(src, src, dst, tuple(ACTIONS))
    if len(actor.v) != 33762 or variant_names(doc, "Archer") != [
        f"Archer{i:02}" for i in range(6)
    ]:
        raise ValueError("Expected the restored six-uniform Archer")
    for name in ACTIONS:
        check_clock(name, sources[name][0], ACTIONS)
    paths = motions(actor, clips, prop_scale(actor, "Archer00"), controls())
    binary = bytearray(actor.data)
    order = {name: i for i, name in enumerate(clips)}
    doc["animations"] = [c for c in doc["animations"] if c["name"] not in ACTIONS]
    for name, (ticks, tracks, copied) in paths.items():
        forest_stage.append(
            doc, binary, name, sources[name], ticks / 25, tracks, copied=copied
        )
    doc["animations"].sort(key=lambda c: order[c["name"]])
    pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
