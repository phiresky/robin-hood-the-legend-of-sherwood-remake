"""Refit weapon contact and low poses after the ladder review."""

import argparse
from pathlib import Path

import extract_sword
import jump_robin
import lean_out
import lift_john
import wake_fit
from finish_cast import run_pass


def select(bank, actions):
    hooks = {}
    references = set()
    for module in (extract_sword, jump_robin, lean_out, lift_john, wake_fit):
        clips, hook, refs = module.select(bank, actions)
        if not clips:
            continue
        if hooks.keys() & clips:
            raise ValueError(f"{bank}: multiple solvers for {hooks.keys() & clips}")
        hooks.update(dict.fromkeys(clips, hook))
        references.update(refs)

    def apply(bank, clip, actor, tracks, original):
        hooks[clip.name](bank, clip, actor, tracks, original)

    return set(hooks), apply, tuple(sorted(references))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("banks", nargs="+")
    parser.add_argument("--prior", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    for bank in args.banks:
        run_pass(bank, args.prior, args.root, "contact", select)
