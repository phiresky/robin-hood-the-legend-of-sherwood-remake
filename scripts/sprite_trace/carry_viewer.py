"""Pack either carrying study for offline, synchronized inspection."""

import argparse
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from cast_export import pack as pack_glb
from merge_poses import write_glb
from scripts.third_person.actors import Model
from shoulder_climb import BOOST, DOWN, LOWER, UP
from shoulder_jump import ACTIONS as JUMPS
from shoulder_jump import LONG as JUMP_LONG
from shoulder_jump import UP as JUMP_UP
from shoulder_ready import RELEASE
from shoulder_stride import WALK
from shoulder_support import HOLD, RIDE
from sprite_origin import NAME as ORIGIN

from cast_viewer import TEMPLATE, bundle, pack
from coverage import animations

CARRIERS = {"LittleJohn": "LittleJohn", "MerryManC": "PeasantC"}
PHASES = (
    ("Lift", "TransitionWaitingUprightCarryingCorpse", "BeingLifted"),
    ("Hold", "WaitingWithCorpse", "BeingCarried"),
    ("Walk", "WalkingWithCorpse", "BeingCarried"),
    ("Set down", "TransitionCarryingCorpseWaitingUpright", "BeingDropped"),
)
SHOULDERS = (
    ("Climb up", BOOST, UP, False),
    ("Balance", HOLD, RIDE, True),
    ("Walk", WALK, RIDE, True),
    ("Climb down", LOWER, DOWN, False),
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


def shoulder_sequence(carrier, passenger, nodes):
    for label, a, b, independent in SHOULDERS:
        if independent:
            if not all(c["extras"]["loop"] for c in (carrier[a], passenger[b])):
                raise ValueError(f"Both actors must loop during {label}")
        elif clock(carrier[a]) != clock(passenger[b]):
            raise ValueError(f"John and Robin have different frame times for {label}")
    result = list(SHOULDERS)
    # Earlier climb previews can include the unregistered solo jumps.
    # Only the fitted jumps have the marker needed for the world-space join.
    if RELEASE not in carrier:
        return result
    for label, jump in (("Jump up", JUMP_UP), ("Long jump", JUMP_LONG)):
        flight = JUMPS[jump]
        if jump not in passenger or flight not in passenger:
            continue
        registered = [
            any(
                nodes[c["target"]["node"]].get("name") == ORIGIN
                for c in passenger[k]["channels"]
            )
            for k in (jump, flight)
        ]
        if not any(registered):
            continue
        if not all(registered):
            raise ValueError(f"Incomplete release markers for {label}")
        if any(
            c["extras"]["loop"]
            for c in (carrier[RELEASE], passenger[jump], passenger[flight])
        ):
            raise ValueError(f"{label} needs finite release and flight clips")
        result.append((label, RELEASE, jump, False, flight))
    return result


def include(src, data, root, actions, *, model=None):
    """Keep the original skinned surfaces and just the clips used in the scene."""
    if model is None:
        model = Model(src)
    clips = {c["name"]: c for c in model.doc["animations"]}
    model.doc["animations"] = [clips[k] for k in dict.fromkeys(actions)]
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
    parser.add_argument(
        "--shoulders",
        action="store_true",
        help="Show Robin climbing onto Little John's shoulders",
    )
    args = parser.parse_args()
    deps = args.dependencies.resolve() / "node_modules"
    root = args.output.resolve()
    root.mkdir(exist_ok=True, parents=True)
    robin = args.models / "RobinHood.glb"
    passenger = animations(robin)
    rider = Model(robin) if args.shoulders else None
    pairs = {}
    for name, suffix in CARRIERS.items():
        if args.shoulders and name != "LittleJohn":
            continue
        actor = args.models / (name + ".glb")
        clips = animations(actor)
        stages = (
            shoulder_sequence(clips, passenger, rider.nodes)
            if args.shoulders
            else sequence(clips, passenger, suffix)
        )
        pairs[name] = stages
        include(actor, args.data, root, [s[1] for s in stages])
    actions = {s[2] for stages in pairs.values() for s in stages}
    actions.update(s[4] for stages in pairs.values() for s in stages if len(s) > 4)
    include(robin, args.data, root, sorted(actions), model=rider)
    script = bundle(deps, "carry.js")
    config = f"const PAIRS={json.dumps(pairs)}, SHOULDERS={json.dumps(args.shoulders)};"
    (root / "app.js").write_text(f"{config}\n{script}")
    shutil.copyfile(deps / "three/LICENSE", root / "three-license.txt")
    shutil.copyfile(TEMPLATE / "carry.html", root / "index.html")


if __name__ == "__main__":
    main()
