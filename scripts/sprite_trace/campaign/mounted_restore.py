"""Restore a native Knight01, Knight02 or Knight03 bank without retiming it.

    python mounted_restore.py source/Knight03.glb native/Knight03.glb
    python mounted_restore.py source/Knight03.glb viewer/Knight03.glb --subdivisions 32

The latter retains exact native samples and inserts contact corrections only
where interpolation needs them. Use cast_export.py --native to recover a
sprite bank from the viewer export.
"""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation

import mounted_restore_tack as tack
import mounted_restore_weapon as weapon
from batches import height, reference_height
from carryfit import subset
from cast_export import export, game_keys
from guard_restore_ik import unit
from leg_posture import leg_tracks
from mounted_restore_fall import dismount, seat
from mounted_restore_mount import neck, rear
from mounted_restore_playback import DISCS, POMMEL, densify, local, points
from mounted_restore_playback import release as release_at
from mounted_restore_pose import evidence, lean, table
from mounted_restore_stride import stride
from repair_cast import append_track, save, validate
from stock_playback import world_matrices


def reins(a, w, release, sides):
    """Guide the reins around the neck from the bit discs to the free palm.

    The muzzle is offset and rotated in the sculpt. Taking its attachment from
    the skinned leather keeps it in place through head turns and rearing.
    """
    base = w[:, a.names["Barrel"]]
    result = {}

    def hold(side):
        glove = w[:, a.names[side + "Hand"]]
        return local(base, glove[:, :3, :3] @ weapon.palm(side) + glove[:, :3, 3])

    palm = np.where((sides == "Left")[:, None], hold("Right"), hold("Left"))
    pommel = local(base, points(a, w, [POMMEL])[:, 0])
    palm += (pommel - palm) * release[:, None]
    discs = points(a, w, DISCS)
    neck = (w[:, a.ids] @ a.inv)[:, a.ids.index(a.names["Neck"])]

    def guide(side, x, y, z):
        return local(base, neck[:, :3] @ [side * x, 1 + y, z, 1.0])

    for side, disk in zip((-1, 1), discs.transpose(1, 0, 2), strict=True):
        cheek = local(base, disk)
        apex = guide(side, 0.191, 0.009, 0.425)
        p1 = cheek * 0.58 + 0.42 * apex
        p1[:, 0] += side * (0.053 if side < 0 else 0.058)
        p1[:, 1] -= 0.041
        p2 = guide(side, 0.214, -0.036, 0.49)
        p3 = guide(side, 0.217, 0.049, 0.345)
        p4 = guide(side, 0.165, 0.167, 0.253) * 0.74 + palm * 0.26
        p4[:, 1] = np.maximum(p4[:, 1], 0.17 - 0.086 * release)
        path = np.stack((cheek, p1, p2, p3, p4, palm), axis=1)
        z = unit(np.gradient(path, axis=1))
        x = unit(np.cross([0.0, 1.0, 0.0], z))
        y = np.cross(z, x)
        frames = np.stack((x, y, z), axis=-1)
        for i in range(6):
            name = f"Rein{side}_{i}"
            result[name, "translation"] = path[:, i]
            result[name, "rotation"] = Rotation.from_matrix(frames[:, i]).as_quat()
    return result


def gather(a, doc):
    world = []
    rows = []
    for c in doc["animations"]:
        tr = leg_tracks(a, c)
        n = len(c["extras"]["frames"])
        keys = game_keys(c["extras"], a.get(c["samplers"][0]["input"]))
        if not np.array_equal(keys, np.arange(n + 1)):
            raise ValueError(f"{c['name']} requires native keys")
        world.append(world_matrices(a, tr)[:-1])
        rows.extend((c["name"], k) for k in range(n))
    w = np.concatenate(world)
    release = np.concatenate(
        [
            release_at(c["name"], np.arange(len(c["extras"]["frames"])))
            for c in doc["animations"]
        ]
    )
    return rows, w, release


def save_motion(a, doc, binary, tracks):
    start = 0
    for clip in doc["animations"]:
        n = len(clip["extras"]["frames"])
        if clip["name"] == "WaitingUpright":
            # Use the same opening pose in viewers that do not autoplay clips.
            # Unmodified channels (notably the tail tip) also need this default.
            for (node, kind), values in leg_tracks(a, clip).items():
                if (node, kind) not in tracks:
                    doc["nodes"][a.names[node]][kind] = values[0].tolist()
        for (node, kind), track in tracks.items():
            values = track[start : start + n]
            arr = validate(
                np.vstack((values, values[-1])), kind, n, clip["extras"]["loop"]
            )
            append_track(doc, binary, clip, (a.names[node], kind), arr)
            if clip["name"] == "WaitingUpright":
                doc["nodes"][a.names[node]][kind] = arr[0].tolist()
        start += n


def check_input(a, doc):
    """Reject remeshed horses before interpreting the three attachment vertices."""
    anchors = np.array(
        [
            [-0.16794, 1.00289, 0.75560],
            [-0.03470, 1.00593, 0.76473],
            [-0.00159, 1.0679, 0.16825],
        ]
    )
    if (
        len(doc["meshes"][0]["primitives"]) != 1
        or len(a.v) <= max(DISCS)
        or not np.allclose(a.v[[*DISCS, POMMEL]], anchors, atol=1.0e-5)
    ):
        raise ValueError("This horse needs a new bit and saddle calibration")
    expected = {name: len(keys) for name, keys in table()["actions"].items()}
    actions = doc["animations"]
    actual = {c["name"]: len(c["extras"]["frames"]) for c in actions}
    if expected != actual or len(actual) != len(actions):
        raise ValueError("The actions do not match the mounted landmark table")


def restore(src, dst, steps=1):
    if (
        src.resolve() == dst.resolve()
        or src.stem not in ("Knight01", "Knight02", "Knight03")
        or steps < 1
    ):
        raise ValueError(
            "Expected a Knight01, Knight02 or Knight03 bank, a distinct output and at least one subdivision"
        )
    a, d = subset(src, ())
    check_input(a, d)
    binary = bytearray(a.data)
    rows, w, release = gather(a, d)
    h = float(reference_height(a.a.asset.extras, np.ptp(a.skin(a.transforms())[:, 1])))
    px = height(src.stem) / h
    d["asset"].setdefault("extras", {})["spriteReferenceHeight"] = h
    targets = evidence(rows)
    world, rise = rear(a, w, rows, px)
    world, rider_feet = seat(a, world, rows)
    world, fall = dismount(a, world, rows, px)
    world, gait = stride(a, world, rows, px, targets.hooves)
    world, head = neck(a, world, rows, px, targets.bridle, reach=0.092)
    world, torso = lean(
        a, world, rows, px, targets.helmet, targets.flail[:, 0], targets.sides
    )
    world, arm = weapon.solve(a, world, rows, px, targets)
    straps = reins(a, world, release, targets.sides)
    # Later passes refine local transforms set by earlier ones. For instance,
    # the dismount supersedes the seated leg pose as a boot leaves its iron.
    change = rise | rider_feet | fall | torso | head | gait | arm | straps
    save_motion(a, d, binary, change)
    tack.replace(a, d, binary)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as tmp:
        raw = Path(tmp) / "motion.glb"
        save(raw, d, binary)
        if steps > 1:
            smooth = Path(tmp) / "playback.glb"
            densify(raw, smooth, steps, px)
            raw = smooth
        export(raw, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument(
        "--subdivisions",
        type=int,
        default=1,
        help="Use 32 for smooth close-up playback",
    )
    settings = parser.parse_args()
    restore(settings.source, settings.destination, settings.subdivisions)
