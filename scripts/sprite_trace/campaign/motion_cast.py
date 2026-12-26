"""Combine independent grip, motion and foot-contact solvers."""

import argparse
from pathlib import Path

import motion_arrow
import motion_axe
import motion_bow
import motion_feet
import motion_lookout
import motion_pole
import motion_robin
import motion_soldier
import motion_stock
from finish_cast import run_pass


def select(bank, actions):
    modules = [
        motion_arrow,
        motion_axe,
        motion_bow,
        motion_feet,
        motion_lookout,
        motion_pole,
        motion_robin,
        motion_soldier,
        motion_stock,
    ]
    if bank.startswith("Archer"):
        import motion_turn

        modules.append(motion_turn)
    return combine(bank, actions, modules)


def combine(bank, actions, modules):
    hooks = {}
    references = set()
    for module in modules:
        selected, hook, refs = module.select(bank, actions)
        if not selected:
            continue
        if hooks.keys() & selected:
            raise ValueError(f"{bank}: multiple solvers for {hooks.keys() & selected}")
        hooks.update(dict.fromkeys(selected, hook))
        references.update(refs)

    def apply(bank, clip, actor, tracks, original):
        hooks[clip.name](bank, clip, actor, tracks, original)

    return set(hooks), apply, tuple(sorted(references))


def run(bank, prior, root):
    run_pass(bank, prior, root, "motion", select, prepare=motion_arrow.prepare)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("banks", nargs="+")
    parser.add_argument("--prior", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    for bank in args.banks:
        run(bank, args.prior, args.root)
