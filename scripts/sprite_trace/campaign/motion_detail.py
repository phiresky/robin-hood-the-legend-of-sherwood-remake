"""Refine low-overlap campaign actions after transition matching."""

import argparse
from pathlib import Path

import motion_aim
import motion_alert
import motion_archer_body
import motion_execute
import motion_extract
import motion_guis
from finish_cast import run_pass
from motion_cast import combine


def select(bank, actions):
    return combine(
        bank,
        actions,
        (
            motion_aim,
            motion_alert,
            motion_archer_body,
            motion_execute,
            motion_extract,
            motion_guis,
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("banks", nargs="+")
    parser.add_argument("--prior", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    for bank in args.banks:
        run_pass(bank, args.prior, args.root, "detail", select)
