"""Join the guards' transitions to their standing loop using all sixteen sprite views."""

import argparse
from pathlib import Path

from carryfit import subset
from fidelity import embedded_frames
from pose_matches import signature
from repair_cast import refit, tracks_for

IDLE = "WaitingUpright"


def matches(a, bank, assets):
    # These approaches to standing have a different foot plant or arm
    # winding. A direct replacement would introduce sliding or a fast turn.
    skip = {
        IDLE,
        "StandingUp",
        "WaitingUprightBoredRandom",
        "TransitionWaitingUprightClimbingLadderUp",
    }
    if bank == "Guard A00":
        skip.update(("TransitionWalkingUprightWaitingUpright", "BeingStrangled"))

    def views(c):
        directions = embedded_frames(assets, bank, c.extras["actionId"])
        if len(directions) != 16 or any(
            len(d) != len(c.extras["frames"]) for d in directions
        ):
            raise ValueError(f"Incomplete directions for {c.name}")
        return directions

    idle = next(c for c in a.a.animations if c.name == IDLE)
    directions = views(idle)
    poses = {}
    for i in range(len(idle.extras["frames"])):
        poses.setdefault(signature(directions, i), i)
    mapping = {}
    for c in a.a.animations:
        if c.name in skip or c.name == "WaitingHidden":
            continue
        directions = views(c)
        for i in range(len(c.extras["frames"])):
            j = poses.get(signature(directions, i))
            if j is not None:
                mapping.setdefault(c.name, {})[i] = j
    return tracks_for(a, idle), mapping


def apply_pose(tr, donor, i, j):
    for key, v in tr.items():
        if key in donor:
            v[i] = donor[key][j]
        elif "Curl" in key[0] and key[1] == "rotation":
            # The relaxed hand has no finger channels in the standing loop.
            v[i] = [0, 0, 0, 1]


def run(src, dst, assets):
    if src.stem not in ("Guard A00", "Guard B00"):
        raise ValueError(src)
    a, _ = subset(src, ("",))
    donor, mapping = matches(a, src.stem, assets)
    if not mapping:
        raise ValueError("No matching guard poses")

    def apply(bank, c, actor, tr, orig):
        for i, j in mapping[c.name].items():
            apply_pose(tr, donor, i, j)

    refit(src, dst, only=set(mapping), hook=apply)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--assets", type=Path, default=Path("CastViewer/assets"))
    args = p.parse_args()
    run(args.src, args.out / args.src.name, args.assets)
