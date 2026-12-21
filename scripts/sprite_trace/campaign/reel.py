"""Showcase playable characters on synchronized original and model tracks."""

import concurrent.futures
import subprocess
import sys
from pathlib import Path

from filmposes import draw_roster
from render import Model
from showfilm import counts, encode, gold, label, middle, muted, pair, row_header

# Each page links three native actions to one sequence of sprite facings.
PAGES = [
    (
        "On the move",
        (8, 7, 6, 5),
        [
            ("RobinHood", "WalkingCrouched", "Crouch walk"),
            ("LadyMarian", "WalkingUpright", "Walk"),
            ("Stuteley", "RunningUpright", "Run"),
        ],
    ),
    (
        "On patrol",
        (4, 3, 2, 1, 0),
        [
            ("Friar Tuck", "WalkingUpright", "Walk"),
            ("WillScarlet", "WalkingUpright", "Shield on back"),
            ("LittleJohn", "RunningUpright", "Run"),
        ],
    ),
    (
        "Special abilities",
        (8, 7, 6, 5),
        [
            ("LittleJohn", "Whistling", "Whistle"),
            ("LadyMarian", "Healing", "Heal"),
            ("Stuteley", "UnlockingTrap", "Disarm trap"),
        ],
    ),
    (
        "Signature moves",
        (8, 7, 6, 5),
        [
            ("RobinHood", "ThrowingPurse", "Throw purse"),
            ("Friar Tuck", "ThrowingWaspNest", "Throw wasp nest"),
            ("WillScarlet", "Strangling", "Strangle"),
        ],
    ),
    (
        "Close combat",
        (5, 6, 7, 8),
        [
            ("WillScarlet", "WalkingShield", "Shield advance"),
            ("Friar Tuck", "StrikingRightSword", "Mace strike"),
            ("RobinHood", "StrafingRightSword", "Sidestep"),
        ],
    ),
]
SLOW_PAGES = [
    (
        "Attack and defense",
        (8, 7, 6, 5),
        [
            ("RobinHood", "ShootingWithBow", "Bow shot"),
            ("WillScarlet", "StrikingRoundRightSword", "Round strike"),
            ("LittleJohn", "ParryingSword", "Staff parry"),
        ],
    ),
    (
        "Defensive footwork",
        (5, 6, 7, 8),
        [
            ("LittleJohn", "ParryingLowSword", "Low parry"),
            ("WillScarlet", "ParryingShield", "Shield block"),
            ("RobinHood", "WalkingBackwardsSword", "Backstep"),
        ],
    ),
]


def cache(bank):
    model = Model(bank, 768)
    for _, directions, cols in PAGES + SLOW_PAGES:
        for actor, action, _ in cols:
            if actor == bank:
                draw_roster(bank, action, directions, model)


def prepare(pages):
    actors = sorted({n for _, _, cols in pages for n, _, _ in cols})

    def job(n):
        subprocess.run([sys.executable, __file__, n], check=True)

    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        list(pool.map(job, actors))


def present(pages, lengths, speed=1):
    for (title, directions, cols), duration in zip(pages, lengths, strict=True):
        base = row_header(
            title,
            "03    /    MOVEMENT IN DETAIL"
            + ("     ·     HALF SPEED" if speed == 2 else ""),
        )
        for j, (n, _, caption) in enumerate(cols):
            x = 350 + 610 * j
            middle(base, x, 906, label(n), 34)
            middle(base, x, 966, caption, 26, gold, 1)
            middle(base, x, 1018, str(counts[n]) + " CLIPS", 20, muted, 1)
        for t in range(duration):
            im = base.copy()
            for j, (n, action, _) in enumerate(cols):
                pair(im, n, t, 350 + 610 * j, 604, duration, action, directions, speed)
            yield im


if __name__ == "__main__":
    if len(sys.argv) > 1:
        cache(sys.argv[1])
    else:
        prepare(PAGES + SLOW_PAGES)
        encode("heroes", present(PAGES, [100] * 5))
        Path("film/heroes.mp4").replace("Cast.mp4")
