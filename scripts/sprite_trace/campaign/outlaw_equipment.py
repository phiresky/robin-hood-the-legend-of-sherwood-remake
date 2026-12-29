"""Refine Will's resting stance and replace close-up equipment on dense animation banks."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from carryfit import subset
from cast_export import game_keys
from guard_restore_ik import arm, corrections, exp, turn, unit
from halberd import prop_scale
from john_restore_playback import read
from outlaw_equipment_mesh import replace
from repair_cast import append_track, save
from restore_outlaws_playback import LINKS, grip, repair_links
from stock_playback import world_matrices


def seed(a, d, px):
    clip = next(c for c in d["animations"] if c["name"] == "WalkingUpright")
    times, tr, _ = read(a, clip)
    ids = game_keys(clip["extras"], times)
    w = world_matrices(a, tr)[ids[7:8]]
    return arm(a, "Left", w, px)[2][0]


def arms(a, px, clip, stance):
    times, tr, _ = read(a, clip)
    w = world_matrices(a, tr)
    changed = set()
    n = len(times)

    def rotate(nodes, bases, pose):
        for node, delta in corrections(nodes, bases, pose):
            key = a.nodes[node].name, "rotation"
            tr[key] = (
                Rotation.from_quat(tr[key]) * Rotation.from_rotvec(delta)
            ).as_quat()
            changed.add(key)

    name = clip["name"]
    idle = (
        name.startswith(("WaitingUpright", "TransitionWaitingUprightBoredWaiting"))
        or name == "TransitionWaitingUprightWaitingUprightBored"
    )
    if idle or name in (
        "TransitionWalkingUprightWaitingUpright",
        "TransitionWaitingUprightWalkingUpright",
    ):
        nodes, _, bases, _ = arm(a, "Left", w, px)
        # Borrow the elbow plane of the walking carry. Keep the subtle
        # changes in torso angle over the idle cycle and both loop ends.
        pose = (bases[:, 0] @ bases[0, 0].T)[:, None] @ stance
        rotate(nodes, bases, pose)
        current = world_matrices(a, tr)
        center, axis = grip(a, px, current, "WillScarlet", "Left")
        old = tr["Flail", "rotation"]
        spin = turn(unit(w[:, a.names["Flail"], :3, 1]), axis)
        tr["Flail", "rotation"] = (
            Rotation.from_rotvec(spin) * Rotation.from_quat(old)
        ).as_quat()
        tr["Flail", "translation"] = center / px
        tr = {k: v.copy() for k, v in tr.items()}
        repair_links(tr, px, np.ones(n, bool))
        changed.add(("Flail", "rotation"))
        changed.update((p, "translation") for p in LINKS)
    if idle or name in (
        "WalkingUpright",
        "WalkingStairs",
        "TransitionWalkingUprightWaitingUpright",
        "TransitionWaitingUprightWalkingUpright",
    ):
        nodes, anchors, bases, _ = arm(a, "Right", w, px)
        amount = np.clip((anchors[:, 3, 0] + 10.8) / 15, 0, 0.24)
        pose = bases.copy()
        pose[:, 1:] = exp(np.c_[np.zeros((n, 2)), -amount])[:, None] @ bases[:, 1:]
        rotate(nodes, bases, pose)
    return {key: tr[key] for key in sorted(changed)}


def build(path, output):
    bank = path.stem
    if path.resolve() == output.resolve() or bank not in ("WillScarlet", "Stuteley"):
        raise ValueError("Specify separate output for WillScarlet or Stuteley")
    a, d = subset(path, ())
    px = prop_scale(a, bank)
    data = bytearray(a.data)
    if bank == "WillScarlet":
        stance = seed(a, d, px)
        for clip in d["animations"]:
            if not any(s in clip["name"] for s in ("Upright", "WalkingStairs")):
                continue
            for (name, kind), v in arms(a, px, clip, stance).items():
                append_track(d, data, clip, (a.names[name], kind), v.astype("<f4"))
    replace(a, d, data, bank, px)
    save(output, d, data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("output", type=Path)
    build(**vars(parser.parse_args()))
