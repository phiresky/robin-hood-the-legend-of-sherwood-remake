"""Pack the two carriers and Robin for offline, synchronized inspection."""

import argparse
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from cast_viewer import TEMPLATE, bundle, pack
from coverage import animations
from scripts.third_person.actors import Model

from cast_export import pack as pack_glb
from merge_poses import write_glb

CARRIERS = {"LittleJohn": "LittleJohn", "MerryManC": "PeasantC"}
PHASES = (
    ("Lift", "TransitionWaitingUprightCarryingCorpse", "BeingLifted"),
    ("Hold", "WaitingWithCorpse", "BeingCarried"),
    ("Walk", "WalkingWithCorpse", "BeingCarried"),
    ("Set down", "TransitionCarryingCorpseWaitingUpright", "BeingDropped"),
)


def clock(clip):
    return [f[0] for f in clip["extras"]["frames"]]


def sequence(carrier, passenger, suffix):
    stages = []
    for label, a, prefix in PHASES:
        b = prefix + suffix
        moving = prefix != "BeingCarried"
        if moving and clock(carrier[a]) != clock(passenger[b]):
            raise ValueError(
                f"{suffix} and Robin have different frame times for {label}"
            )
        if not moving and len(clock(passenger[b])) != 1:
            raise ValueError(f"Expected a single shoulder pose in {b}")
        stages.append([label, a, b])
    return stages


def include(src, data, root, actions):
    """Keep the original skinned surfaces and just the clips used in the scene."""
    model = Model(src)
    clips = {c["name"]: c for c in model.doc["animations"]}
    model.doc["animations"] = [clips[k] for k in actions]
    with TemporaryDirectory(dir=root) as tmp:
        part = Path(tmp) / src.name
        write_glb(part, *pack_glb(model))
        pack(part, data, root, None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("models", type=Path)
    parser.add_argument("dependencies", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    deps = args.dependencies.resolve() / "node_modules"
    root = args.output.resolve()
    root.mkdir(exist_ok=True, parents=True)
    robin = args.models / "RobinHood.glb"
    passenger = animations(robin)
    pairs = {}
    for name, suffix in CARRIERS.items():
        actor = args.models / (name + ".glb")
        stages = sequence(animations(actor), passenger, suffix)
        pairs[name] = stages
        include(actor, args.data, root, [a for _, a, _ in stages])
    actions = sorted({b for stages in pairs.values() for _, _, b in stages})
    include(robin, args.data, root, actions)
    script = bundle(deps, "carry.js")
    (root / "app.js").write_text(f"const PAIRS={json.dumps(pairs)};\n{script}")
    shutil.copyfile(deps / "three/LICENSE", root / "three-license.txt")
    shutil.copyfile(TEMPLATE / "carry.html", root / "index.html")


if __name__ == "__main__":
    main()
