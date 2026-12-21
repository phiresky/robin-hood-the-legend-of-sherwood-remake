"""Smooth presentation of the two Robins and the six narrative roster pages.

Run from the cast staging directory. With no arguments, render all seven shots.
Pass double or zero-based page numbers (1 through 6) to update selected shots.
The model's camera moves each tick. The sprite uses the nearest native view.
"""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from film_actions import LABELS, facings, roster_action
from sequence import pair
from sequence import prepare as prepare_bank
from showfilm import F, counts, encode, gold, groups, label, middle, muted, row_header

PAGES = range(1, 7)


def columns(page):
    """Match the original action, timing, layout and angle limits."""
    if page is None:
        banks = ["RobinHood", "RobinTown"]
        width, first, duration = 900, 510, 125
    else:
        if page not in PAGES:
            raise ValueError(f"Unknown narrative page {page}")
        banks = groups[page][1].split("|")
        width = 1810 / len(banks)
        first, duration = 55 + width / 2, 90
    for i, bank in enumerate(banks):
        actions = ((roster_action(bank), -duration),)
        yield bank, actions, facings(bank), round(first + i * width), width, duration


def prepare(page):
    for bank, actions, directions, _, _, duration in columns(page):
        prepare_bank(bank, actions, directions, duration)


def frames(page):
    cols = list(columns(page))
    if page is None:
        base = row_header("Two versions of Robin", "01    /    CHARACTER DESIGN")
    else:
        base = row_header(
            groups[page][0],
            f"04    /    CAMPAIGN ROSTER                                      {page + 1:02}   /   {len(groups)}",
        )

    for bank, _, _, x, _, _ in cols:
        clips = f"{counts[bank]} CLIPS"
        if page is None:
            middle(base, x, 928, label(bank), 41)
            middle(base, x, 990, clips, 23, gold, 1)
        else:
            middle(base, x, 906, label(bank), 31)
            middle(base, x, 966, LABELS[roster_action(bank)], 26, gold, 1)
            middle(base, x, 1018, clips, 20, muted, 1)

    for tick in range(cols[0][-1]):
        canvas = base.copy()
        for bank, actions, directions, x, width, duration in cols:
            pair(canvas, bank, actions, directions, tick, x, width, duration)
        yield canvas


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shots", nargs="*", default=["double", *map(str, PAGES)])
    args = parser.parse_args()
    for shot in args.shots:
        page = None if shot == "double" else int(shot)
        prepare(page)
        name = "double" if page is None else f"smooth-{page:02}"
        # Never destroy the previous shot if rendering or encoding fails.
        with TemporaryDirectory(dir=F) as staging:
            encode(f"{Path(staging).name}/{name}", frames(page))
            for file in Path(staging).iterdir():
                file.replace(F / file.name)


if __name__ == "__main__":
    main()
