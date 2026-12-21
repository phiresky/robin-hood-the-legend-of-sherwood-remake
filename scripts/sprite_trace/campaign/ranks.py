"""Render the campaign roster with complete sequences for each fighting role.

Run ranks.py from the cast staging directory. Both the story and combat pages
prepare matching source sprites and rendered views before encoding.
Use --action-pages to encode only the ten combat pages as separate MP4s.
Each model turns continuously between the eight native sprite directions.
"""

import argparse
import concurrent.futures
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from showfilm import (
    F,
    counts,
    encode,
    gold,
    groups,
    label,
    middle,
    muted,
    row_header,
)

# One eight-second shot per unit. The columns vary their stance, footwork
# and attacks so palette variants demonstrate different parts of the move set.
DURATION = 200
ACTIVE = (0, 7, 8, 9, 10, 11, 12, 13, 14, 15)
TOTAL = len(ACTIVE) * DURATION + (len(groups) - len(ACTIVE)) * 90

WALK = (("WalkingUpright", -44), ("TransitionWalkingUprightWaitingUpright", 5))
RUN = (("RunningUpright", -32), ("TransitionRunningUprightWaitingUpright", 13))
PATROL = (("WalkingUpright", -22), ("TransitionWalkingUprightRunningUpright", 5), *RUN)
STEP = (("WalkingSword", -25),)
SIDE = (("StrafingRightSword", -28),)
BACK = (("WalkingBackwardsSword", -25),)
LEFT = (("StrafingLeftSword", -28),)
PARRY = (
    ("TransitionWaitingSwordParryingSword", 6),
    ("ParryingSword", 13),
    ("TransitionParryingSwordWaitingSword", 6),
)
BLOCK = (
    ("RaisingShield", 9),
    ("WaitingShield", 8),
    ("ParryingShield", 12),
    ("LoweringShield", 9),
)
CALL = (("GatheringSoldiers", 33),)
SIGNAL = (("Pointing", 27),)
THRUST = (("StrikingStraightStrongSword", 28),)
CUT = (("StrikingRightSword", 24),)
SWEEP = (("StrikingRoundLeftSword", 30),)
RETURN = (("StrikingLeftSword", 23),)
LOW = (("ParryingLowSword", 22),)


def settle(*moves):
    actions = sum(moves, ())
    remaining = DURATION - sum(abs(t) for _, t in actions)
    if remaining < 12:
        raise ValueError(f"No time to recover after {actions}")
    return (*actions, ("WaitingUpright", -remaining))


def fight(start, *moves):
    return settle(
        start,
        (("TransitionRaisingSword", 18),),
        *moves,
        (("TransitionLoweringSword", 18),),
    )


def shoot(start, up, load):
    suffix = "Up" if up else ""
    return settle(
        start,
        (
            ("TransitionEquipBow", 12),
            ("TransitionLoadingBow", load),
            ("TransitionRaisingBow", 9),
            ("AimingWithBow" + suffix, 22),
            ("ShootingWithBow" + suffix, 14),
            ("TransitionLoweringBow", 10),
            ("TransitionUnequipBow", 11),
        ),
    )


def tracks(page):
    if page == 0:
        return [
            fight(WALK, STEP, BLOCK, CUT),
            fight(RUN, SIDE, THRUST, BACK),
            fight(WALK, (("Provoking", 25),), CUT, LEFT),
            shoot(PATROL, False, 23),
            fight(WALK, LEFT, PARRY, SWEEP),
        ]
    if page in (7, 8):
        load = 21 if page == 7 else 46
        return [
            shoot(WALK, False, load),
            shoot(RUN, True, load),
            fight(WALK, LEFT, THRUST, BACK),
            shoot(SIGNAL, False, load),
            shoot(WALK, True, load),
            fight(PATROL, PARRY, CUT, STEP),
        ]
    if page == 15:
        return [
            fight(WALK, STEP, THRUST, BACK),
            settle(
                PATROL,
                (
                    ("TransitionCharging", 34),
                    ("RunningUpright", -32),
                    ("TransitionRunningUprightWaitingUpright", 14),
                ),
            ),
            fight(RUN, LEFT, (("StrikingRoundRightSword", 42),), BACK),
        ]
    if page in (13, 14):
        poses = [
            fight(CALL, STEP, THRUST, BACK),
            fight(WALK, LEFT, CUT, PARRY),
            fight(SIGNAL, SIDE, SWEEP, STEP),
            fight(RUN, STEP, LOW, RETURN),
            settle(WALK, CALL, SIGNAL, RUN),
        ]
        return poses[:4] if page == 13 else poses[::-1]
    if page in (9, 10, 11, 12):
        defense = BLOCK if page == 11 else PARRY
        moves = [
            fight(WALK, STEP, THRUST, BACK),
            fight(RUN, SIDE, CUT, LOW),
            fight(WALK, defense, RETURN, LEFT),
            fight(PATROL, STEP, SWEEP),
            fight(SIGNAL, LEFT, THRUST, SIDE),
            fight(RUN, LOW, RETURN, BACK),
        ]
        # Swap sword combinations between ranks and the two guard companies.
        if page in (10, 12):
            moves = [
                fight(RUN, LEFT, SWEEP, SIDE),
                fight(WALK, STEP, PARRY, CUT),
                fight(SIGNAL, STEP, RETURN, CUT),
                fight(PATROL, SIDE, THRUST),
                fight(WALK, LOW, CUT, BACK),
                fight(RUN, STEP, SWEEP, LEFT),
            ]
        shift = (page - 9) % 6
        return moves[shift:] + moves[:shift]
    raise ValueError(f"Static page {page}")


def columns(page):
    banks = groups[page][1].split("|")
    directions = tuple(range(11, 3, -1) if page % 2 else range(4, 12))
    return [
        (bank, actions, directions)
        for bank, actions in zip(banks, tracks(page), strict=True)
    ]


def check():
    for page in ACTIVE:
        for bank, actions, directions in columns(page):
            if sum(abs(t) for _, t in actions) != DURATION or not all(
                0 <= d < 16 for d in directions
            ):
                raise ValueError(f"{bank}: invalid timeline or direction")
            with Path("models", bank + ".glb").open("rb") as f:
                size = int.from_bytes(f.read(20)[12:16], "little")
                clips = {a["name"] for a in json.loads(f.read(size))["animations"]}
            missing = {n for n, _ in actions} - clips
            missing.update(n for n, _ in actions if n not in CAPTIONS)
            if missing:
                raise ValueError(f"{bank}: {missing}")
    print(TOTAL, "roster frames,", len(ACTIVE) * DURATION, "combat frames", flush=True)


def worker(bank):
    from sequence import prepare

    for page in ACTIVE:
        for name, actions, directions in columns(page):
            if name == bank:
                prepare(name, actions, directions, DURATION)
                return
    raise ValueError(bank)


def cache(jobs, separate=False):
    # Begin encoding a finished page while the workers prepare the next one.
    pages = (15, 11, 12, 9, 10, 7, 8, 13, 14, 0)

    def launch(bank):
        subprocess.run([sys.executable, __file__, "--bank", bank], check=True)
        print("ready", bank, flush=True)

    with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        work = {
            page: [pool.submit(launch, bank) for bank, _, _ in columns(page)]
            for page in pages
        }
        for page, futures in work.items():
            for future in futures:
                future.result()
            if separate:
                encode_page(page)


CAPTIONS = {
    "WalkingUpright": "Walk",
    "TransitionWalkingUprightWaitingUpright": "Walk",
    "RunningUpright": "Run",
    "TransitionWalkingUprightRunningUpright": "Run",
    "TransitionRunningUprightWaitingUpright": "Run",
    "WalkingSword": "Advance",
    "WalkingBackwardsSword": "Backstep",
    "StrafingRightSword": "Strafe right",
    "StrafingLeftSword": "Strafe left",
    "TransitionWaitingSwordParryingSword": "Parry",
    "ParryingSword": "Parry",
    "TransitionParryingSwordWaitingSword": "Parry",
    "ParryingLowSword": "Low parry",
    "RaisingShield": "Raise shield",
    "WaitingShield": "Raise shield",
    "ParryingShield": "Block",
    "LoweringShield": "Lower shield",
    "GatheringSoldiers": "Rally troops",
    "Pointing": "Signal",
    "StrikingStraightStrongSword": "Thrust",
    "StrikingRightSword": "Right strike",
    "StrikingLeftSword": "Left strike",
    "StrikingRoundRightSword": "Round strike",
    "StrikingRoundLeftSword": "Round strike",
    "Provoking": "Taunt",
    "TransitionCharging": "Charge",
    "WaitingUpright": "At rest",
    "TransitionRaisingSword": "Ready weapon",
    "TransitionLoweringSword": "Lower weapon",
    "TransitionEquipBow": "Ready weapon",
    "TransitionLoadingBow": "Load",
    "TransitionRaisingBow": "Aim",
    "AimingWithBow": "Aim",
    "AimingWithBowUp": "Aim high",
    "ShootingWithBow": "Shoot",
    "ShootingWithBowUp": "Shoot high",
    "TransitionLoweringBow": "Lower weapon",
    "TransitionUnequipBow": "Lower weapon",
}


def present(page):
    from sequence import pair

    if page not in ACTIVE:
        from smooth_story import frames, prepare

        prepare(page)
        yield from frames(page)
        return
    title = groups[page][0]
    cols = columns(page)
    base = row_header(
        title,
        f"04    /    CAMPAIGN ROSTER                                      {page + 1:02}   /   {len(groups)}",
    )
    width = 1810 / len(cols)
    centers = [round(55 + width * (j + 0.5)) for j in range(len(cols))]
    for x, (bank, _, _) in zip(centers, cols, strict=True):
        middle(base, x, 906, label(bank), 31 if len(cols) < 6 else 27)
        middle(base, x, 1018, str(counts[bank]) + " CLIPS", 20, muted, 1)
    for t in range(DURATION):
        canvas = base.copy()
        for x, (bank, actions, directions) in zip(centers, cols, strict=True):
            action = pair(canvas, bank, actions, directions, t, x, width, DURATION)
            caption = CAPTIONS[action]
            if bank.startswith("Knight"):
                caption = {
                    "Run": "Gallop",
                    "Strafe left": "Sidestep",
                }.get(caption, caption)
            middle(canvas, x, 966, caption, 26, gold, 1)
        yield canvas


def film():
    for page in range(len(groups)):
        print("render", groups[page][0], flush=True)
        yield from present(page)


def render_roster():
    target = F / "ranks.mp4"
    backup = Path("refinement/ranks-original.mp4")
    if target.exists() and not backup.exists():
        backup.parent.mkdir(exist_ok=True, parents=True)
        shutil.copy2(target, backup)
    key = "ranks-sequences"
    updated = F / (key + ".mp4")
    if updated.exists():
        raise FileExistsError(updated)
    encode(key, film())
    verify_frames(updated, TOTAL)
    updated.replace(target)


def encode_page(page):
    name = f"smooth-{page:02}"
    with tempfile.TemporaryDirectory(dir=F) as tmp:
        key = Path(tmp).name + "/" + name
        encode(key, present(page))
        part = F / (key + ".mp4")
        verify_frames(part, DURATION)
        part.replace(F / (name + ".mp4"))


def verify_frames(updated, expected):
    count = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-count_frames",
            "-show_entries",
            "stream=nb_read_frames",
            "-of",
            "csv=p=0",
            str(updated),
        ]
    )
    if int(count) != expected:
        raise ValueError(f"Expected {expected} decoded frames, got {count!r}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bank")
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--cached", action="store_true")
    parser.add_argument("--action-pages", action="store_true")
    args = parser.parse_args()
    if args.bank:
        worker(args.bank)
    else:
        check()
        if not args.check and not args.cached:
            cache(args.jobs, args.action_pages)
        elif args.cached and args.action_pages and not args.check:
            for page in ACTIVE:
                encode_page(page)
        if not args.check and not args.action_pages:
            render_roster()
