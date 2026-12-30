"""Assemble the restored forest animation preview from the clean 142-clip actor.

Start with the unpinned version after leg_posture. Only include connected
actions with a fit for the restored body. Keep the original bank available
for the actions that are still undergoing review.
"""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import forest_bow_reaction as bow
import forest_recoil as recoil
from carryfit import subset
from cast_export import export
from forest_load import LOAD
from forest_stow import Stowed
from repair_cast import save


def apply(a, doc):
    binary, curves, core = recoil.prepare(a, doc)
    bow.apply(a, doc, binary, curves[LOAD])
    stowed = Stowed(a)
    stowed.apply(doc, binary)
    names = (*core, *bow.ACTIONS, *stowed.clips)
    if len(set(names)) != len(names):
        raise ValueError("Multiple fits for the same action")
    return binary, names


def build(src, dst):
    if src.resolve() == dst.resolve() or (dst.exists() and src.samefile(dst)):
        raise ValueError("Use a separate forest review file")
    a, doc = subset(src, ())
    clips = {c["name"]: c for c in doc["animations"]}
    if len(clips) != 142 or len(clips) != len(doc["animations"]):
        raise ValueError("Expected the complete forest motion bank")
    binary, names = apply(a, doc)
    doc["animations"] = [clips[k] for k in names]
    doc["asset"]["extras"].pop("playbackSubdivisions", None)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        staged = Path(tmp) / dst.name
        save(staged, doc, binary)
        packed = Path(tmp) / "packed.glb"
        export(staged, packed)
        packed.replace(dst)
    return len(names), sum(len(c["extras"]["frames"]) for c in doc["animations"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    count, frames = build(**vars(parser.parse_args()))
    print(f"{count} actions, {frames} native poses")
