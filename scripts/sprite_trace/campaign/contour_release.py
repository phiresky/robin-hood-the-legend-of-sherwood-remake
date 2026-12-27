"""Combine separately fitted geometry, textures, motions and lighting.

Work from output/cast in an empty staging directory. A rejected bank reuses
the complete previous pair of model and packed sprites. Only move a package
to the game after reconstruct_pixels has independently decoded it.
"""

import argparse
import json
import tempfile
from pathlib import Path

import crossbow_recovery
import phase2_motion
import pixel_guard
import weapon_recovery
from contour_bake import bake
from repair_cast import refit


def accept(before, after):
    return (
        after["loss"] < before["loss"]
        and after["iou"] >= before["iou"]
        and after["mae"] <= before["mae"]
        and after["shadow"] <= before["shadow"]
    )


def pose(bank, src, dest, actions, exclude, *, legs_fitted=False):
    legs = phase2_motion.select(bank, actions) - exclude
    if legs_fitted:
        legs.clear()
    equipment = (
        crossbow_recovery if crossbow_recovery.targets(bank) else weapon_recovery
    )
    weapons = equipment.targets(bank).intersection(actions) - exclude

    def move(bank, clip, actor, tr, original):
        if clip.name in legs:
            phase2_motion.hook(bank, clip, actor, tr, original)
        if clip.name in weapons:
            equipment.hook(bank, clip, actor, tr, original)

    while True:
        if not (legs or weapons):
            dest.unlink(missing_ok=True)
            dest.hardlink_to(src)
            return set()
        refit(
            src,
            dest,
            only=legs | weapons,
            hook=move,
            isolated=True,
            references=("WaitingUpright",),
        )
        changed = set(json.loads(dest.with_suffix(".json").read_bytes()))
        veto = pixel_guard.rejected(bank, src, dest) if changed else {}
        drop = changed.intersection(veto)
        if not drop:
            return changed
        print(bank, "temporal checks", veto, flush=True)
        for group in ({phase2_motion.LIFT, phase2_motion.DROP}, phase2_motion.KNEEL):
            if drop & group:
                drop.update(group)
        legs -= drop
        weapons -= drop


def release(bank, prior, root, *, legs_fitted=False):
    actions = json.loads((prior / "roster.json").read_bytes())[bank]["actions"]
    model = root / "models" / (bank + ".glb")
    archive = root / "incremental" / (bank + ".zip")
    snapshot = root / "results" / (bank + ".bake.json")
    marker = root / ("complete-" + bank)
    if marker.exists():
        raise FileExistsError(marker)
    with tempfile.TemporaryDirectory(dir=root) as work:
        candidate = Path(work) / model.name
        exclude = set()
        while True:
            changed = pose(
                bank, model, candidate, actions, exclude, legs_fitted=legs_fitted
            )
            report = bake(bank, prior, root, candidate)
            clips = report["clips"]
            drop = {
                n
                for n in changed
                if clips[n]["after"]["loss"] > clips[n]["before"]["loss"] + 0.002
            }
            if not drop:
                break
            for group in (
                {phase2_motion.LIFT, phase2_motion.DROP},
                phase2_motion.KNEEL,
            ):
                if drop & group:
                    drop.update(group)
            exclude.update(drop)
        passed = bool(accept(report["before"], report["after"]))
        if passed:
            candidate.replace(model)
        else:
            for path in (model, archive):
                path.unlink()
                path.hardlink_to(prior / path.parent.name / path.name)
        report["accepted"] = passed
        report["candidate"] = report.pop("after")
        for action in actions:
            clips.setdefault(action, {})["reason"] = (
                "" if action in changed else "prior motion"
            )
        snapshot.write_text(json.dumps(report, indent=2))
        marker.touch()
        print(bank, "accepted", passed, len(changed), "motions", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("prior", type=Path)
    p.add_argument("root", type=Path)
    p.add_argument("banks", nargs="+")
    args = p.parse_args()
    for b in args.banks:
        release(b, args.prior, args.root)
