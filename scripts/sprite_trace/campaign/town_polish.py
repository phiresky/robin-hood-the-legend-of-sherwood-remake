"""Correct the open-cape high draw in RobinTown's interpolated playback GLB."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation

from carryfit import subset
from cast_export import export, game_keys
from halberd import prop_scale
from leg_posture import ease, leg_tracks, orientation
from reconstruct_bow import _axes
from repair_cast import append_track, save, validate
from stock_playback import world_matrices
from town_contacts import OPEN_REST

HIGH = "AimingWithBowUp"
SHOT = "ShootingWithBowUp"
RAISE = "TransitionRaisingBow"
LOWER = "TransitionLoweringBow"
TARGETS = {HIGH, SHOT, RAISE, LOWER}


def mix(a, b, x):
    start = Rotation.from_matrix(a)
    change = (Rotation.from_matrix(b) * start.inv()).as_rotvec()
    return (Rotation.from_rotvec(change * x[:, None]) * start).as_matrix()


def route(a, tr, reference, name, t, px):
    """Keep the arrow, string and grasp aligned at fractional game frames t."""
    w = world_matrices(a, tr)
    if name == HIGH:
        amount = np.ones_like(t)
    elif name == SHOT:
        amount = 1 - ease(t / 1.1)
    else:
        amount = ease((t if name == RAISE else 2 - t) / 1.12)
    # Match the arm extended next to the head during the level draw.
    # Rotate its elbow plane downwards as the bow lifts.
    turn = Rotation.from_euler("yx", [-9, 15], degrees=True).as_matrix()
    parent = orientation(w[:, a.names["RightShoulder"]])
    for part in ("RightArm", "RightForeArm", "RightHand"):
        node = a.names[part]
        desired = turn @ orientation(reference[node])
        current = mix(orientation(w[:, node]), desired, amount)
        tr[part, "rotation"] = Rotation.from_matrix(
            parent.transpose(0, 2, 1) @ current
        ).as_quat()
        parent = current
    # Look up the shaft and track the arrow into the release.
    head = orientation(w[:, a.names["Head"]])
    gaze = Rotation.from_euler("yx", [16, -9], degrees=True).as_matrix()
    eye = amount if name != SHOT else 1 - ease((t - 0.35) / 1.9)
    parent = orientation(w[:, a.names["neck"]])
    tr["Head", "rotation"] = Rotation.from_matrix(
        parent.transpose(0, 2, 1) @ mix(head, gaze @ head, eye)
    ).as_quat()
    w = world_matrices(a, tr)
    for i, m in enumerate(w):
        if not tr["Arrow", "scale"][i].any() or amount[i] == 0:
            continue
        B = m[a.names["Bow"]]
        rest = B[:3, 3] - 0.129 * 1.78 * B[:3, 2]
        draw = m[a.names["RightGrasp"], :3, 3]
        if name == SHOT and i:
            # Use the same flight speed and string recovery as the level shot.
            # The arrow keeps its release direction as the bow arm lowers.
            ray = Rotation.from_quat(tr["Arrow", "rotation"][0])
            draw = tr["Arrow", "translation"][0] + ray.apply([0.0, 51 * t[i] / px, 0.0])
            tr["Arrow", "rotation"][i] = ray.as_quat()
            nock = rest + (draw - rest) * np.clip(
                (rest - draw) @ B[:3, 2] * px / 3, 0, 1
            )
        else:
            guide = B[:3, 3] + B[:3, :3] @ OPEN_REST / px
            tr["Arrow", "rotation"][i] = _axes(guide - draw, B[:3, 1])
            nock = draw
        tr["Arrow", "translation"][i] = draw
        for node in ("Upper string", "Lower string"):
            delta = nock - tr[node, "translation"][i]
            tr[node, "rotation"][i] = _axes(delta, B[:3, 0])
            tr[node, "scale"][i, 1] = np.linalg.norm(delta) / 1.79


def build(src, dst):
    if src.resolve() == dst.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the motion source intact")
    a, doc = subset(src, ())
    px = prop_scale(a, "RobinTown")
    table = {c["name"]: c for c in doc["animations"]}
    reference = world_matrices(a, leg_tracks(a, table["AimingWithBow"]))[0]
    data = bytearray(a.data)
    for name in sorted(TARGETS):
        c = table[name]
        old = leg_tracks(a, c)
        tr = {k: v.copy() for k, v in old.items()}
        times = a.get(c["samplers"][0]["input"]).ravel()
        ids = game_keys(c["extras"], times)
        if name == SHOT and ids[1] == 1:
            raise ValueError("Polish the playback GLB before sampling native frames")
        t = np.interp(times, times[ids], np.arange(len(ids)))
        if not c["extras"]["loop"]:
            t[-1] = t[-2]
        route(a, tr, reference, name, t, px)
        for key, v in tr.items():
            if np.array_equal(v, old[key]):
                continue
            node, kind = key
            vals = validate(v, kind, len(times) - 1, c["extras"]["loop"])
            append_track(doc, data, c, (a.names[node], kind), vals)
    dst.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        staged = Path(tmp) / dst.name
        save(staged, doc, data)
        export(staged, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
