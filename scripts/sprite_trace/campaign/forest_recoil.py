"""Rebuild forest Robin's fitted arrow reactions on the restored rig.

The fitted poses use a 12-step clock between successive native images. The
arrow is attached at the left shoulder up to the pickup. Its center and axis
were triangulated across the original views. The hand steers it during the
pull, then the arrow falls clear of the legs and staff. Mount translations
are local to the spine and assume the two studs from forest_wait.pin_mounts.
"""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation, Slerp

from carryfit import subset
from cast_export import export, game_keys
from guard_restore_playback import read_tracks, write_tracks
from repair_cast import append_track, save, validate

STEPS = 12
STANDING = "ExtractingArrowUpright"
CROUCHED = "ExtractingArrowCrouched"
ARMED = "ExtractingArrowSword"
ACTIONS = (STANDING, CROUCHED, ARMED)
VISIBILITY = ("ExtractionArrow", "scale")


def fits():
    return json.loads(Path(__file__).with_suffix(".json").read_text())


def clock(extras, times):
    """Preserve game and intermediate keys, including the denser impact shake."""
    old = game_keys(extras, times)
    source = times[old[:-1]].astype(float)
    frames = np.arange(len(source)) * STEPS
    # Merge coincident samples in frame space to avoid sub-microsecond intervals.
    offsets = np.interp(times[:-1], source, frames)
    if times[-2] != source[-1]:
        raise ValueError("Expected one hold after the last visible pose")
    adjacent = np.rint(offsets)
    match = abs(offsets - adjacent) < 0.0001
    offsets[match] = adjacent[match]
    grid = np.union1d(np.arange(frames[-1] + 1), offsets)
    refined = np.r_[np.interp(grid, frames, source), times[-1]].astype("<f4")
    indices = np.searchsorted(grid, offsets)
    refined[indices] = times[:-1]
    if not np.all(np.diff(refined) > 0):
        raise ValueError("Ambiguous reaction timestamps")
    if not np.array_equal(refined[game_keys(extras, refined)], times[old]):
        raise ValueError("Lost a native pose")
    return refined, grid


def sample(key, curve, grid):
    points = np.array(curve, dtype=float)
    x = points[:, 0]
    values = points[:, 1:]
    kind = key[1]
    if x[0] != 0 or np.any(np.diff(x) <= 0) or x[-1] > grid[-1]:
        raise ValueError(f"{key} has invalid fit times")
    if len(x) == 1 or kind == "scale":
        dense = values[np.searchsorted(x, grid, side="right") - 1]
    elif x[-1] != grid[-1]:
        raise ValueError(f"{key} is missing the final pose")
    elif kind == "rotation":
        if np.max(abs(np.linalg.norm(values, axis=1) - 1)) > 0.0001:
            raise ValueError(f"Bad rotation on {key}")
        dense = Slerp(x, Rotation.from_quat(values))(grid).as_quat()
    elif kind == "translation":
        dense = np.column_stack([np.interp(grid, x, v) for v in values.T])
    else:
        raise ValueError(f"Unsupported channel {key}")
    return validate(np.vstack([dense, dense[-1]]), kind, len(grid), False)


def solve(name, extras, times, data):
    if (
        name not in ACTIONS
        or extras["loop"]
        or [f[0] for f in extras["frames"]] != data[name]["wait"]
    ):
        raise ValueError(f"Unexpected reaction layout for {name}")
    refined, grid = clock(extras, times)
    tracks = {}
    for channel, curve in data[name]["channels"].items():
        key = tuple(channel.rsplit(" ", 1))
        tracks[key] = sample(key, curve, grid)
    return refined, tracks


def apply(actor, doc, binary):
    clips = {c["name"]: c for c in doc["animations"]}
    data = fits()
    for name in ACTIONS:
        clip = clips[name]
        times, original, _ = read_tracks(actor, clip)
        refined, tracks = solve(name, clip["extras"], times, data)
        if set(original) - set(tracks):
            raise ValueError(
                f"Unfitted channels on {name}: {set(original)-set(tracks)}"
            )
        write_tracks(actor, doc, binary, clip, times, original, refined, tracks)
        node, path = VISIBILITY
        target = {"node": actor.names[node], "path": path}
        (channel,) = [ch for ch in clip["channels"] if ch["target"] == target]
        # Never stretch the arrow to zero during its last visible flight.
        clip["samplers"][channel["sampler"]]["interpolation"] = "STEP"


def prepare(a, d):
    """Pin the case once and fit the connected idle, bow and recoil actions."""
    import forest_bow_restore as bow
    from forest_wait import IDLE, pin_mounts, pose
    from halberd import prop_scale

    px = prop_scale(a, "RobinHood")
    if not 34.44 < px < 34.47:
        raise ValueError("Unexpected forest body scale")
    clips = {c["name"]: c for c in d["animations"]}
    idle = pose(a, clips[IDLE], px)
    binary = pin_mounts(a, d, px)
    curves = {n: read_tracks(a, clips[n])[1] for n in sorted(bow.ACTIONS)}
    bow.solve(a, curves, px, idle)
    curves[IDLE] = {
        key: validate(v, key[1], len(v) - 1, True) for key, v in idle.items()
    }
    for name, tr in curves.items():
        for (node, path), v in tr.items():
            append_track(d, binary, clips[name], (a.names[node], path), v)
    apply(a, d, binary)
    return binary, curves, (IDLE, *ACTIONS, *sorted(bow.ACTIONS))


def preview(src, dst):
    """Export the idle, bow and recoil review set from the unpinned clean bank."""
    if src.resolve() == dst.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Use a separate review file")
    a, d = subset(src, ())
    binary, _, names = prepare(a, d)
    clips = {c["name"]: c for c in d["animations"]}
    d["animations"] = [clips[k] for k in names]
    d["asset"]["extras"].pop("playbackSubdivisions", None)
    dst.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        staged = Path(tmp) / dst.name
        save(staged, d, binary)
        export(staged, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    args = parser.parse_args()
    preview(args.src, args.dst)
