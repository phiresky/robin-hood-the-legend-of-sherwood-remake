"""Refit carried bodies, seated transitions, recovery, net handling and combat."""

import argparse
from pathlib import Path

import motion_archer_melee
import motion_carry
import motion_crenel
import motion_heavy
import motion_net
import motion_search
import motion_sit
import motion_stun
import motion_town
import motion_twist
from finish_cast import run_pass
from motion_cast import combine


def select(bank, actions):
    selected, fit, references = combine(
        bank,
        actions,
        (
            motion_archer_melee,
            motion_carry,
            motion_crenel,
            motion_heavy,
            motion_net,
            motion_search,
            motion_sit,
            motion_stun,
            motion_town,
        ),
    )

    def apply(bank, clip, actor, tracks, original):
        fit(bank, clip, actor, tracks, original)
        motion_twist.smooth(bank, clip, actor, tracks)

    return selected, apply, references


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("banks", nargs="+")
    parser.add_argument("--prior", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    for bank in args.banks:
        run_pass(bank, args.prior, args.root, "recovery", select)
