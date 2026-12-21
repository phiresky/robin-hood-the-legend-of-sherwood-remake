"""Animate each hero walking, stopping, performing a special action and resting."""

import concurrent.futures
import subprocess
import sys
from pathlib import Path

from sequence import pair, prepare
from showfilm import counts, encode, gold, label, middle, muted, row_header

DURATION = 300
GROUPS = [
    (
        "Fieldcraft",
        (8, 7, 6, 5.25, 5, 5.25, 6, 7, 8),
        [
            ("Stuteley", "UnlockingTrap", "Disarm trap"),
            ("LadyMarian", "Healing", "Heal"),
            ("LittleJohn", "Whistling", "Whistle"),
        ],
    ),
    (
        "Distractions and ambushes",
        (0, 1, 2, 3, 3.75, 4.25, 5, 6, 7),
        [
            ("WillScarlet", "Strangling", "Strangle"),
            ("RobinHood", "ThrowingPurse", "Throw purse"),
            ("Friar Tuck", "ThrowingWaspNest", "Throw wasp nest"),
        ],
    ),
]


def sequence(special):
    # Three full stride cycles arrive on the leading foot. Give the
    # shorter special actions enough screen time for pose comparison.
    actions = [
        ("WalkingUpright", -66),
        ("TransitionWalkingUprightWaitingUpright", 8),
        ("WaitingUpright", -18),
    ]
    if special == "Strangling":
        actions.extend([("RaisingToStrangle", 31), (special, 52)])
    else:
        actions.append((special, 83))
    actions.extend(
        [
            ("WaitingUpright", -13),
            ("TransitionWaitingUprightWaitingUprightBored", 28),
            ("WaitingUprightBored", -39),
            ("WaitingUprightBoredRandom", 45),
        ]
    )
    return tuple(actions)


def cache(bank):
    for _, directions, cols in GROUPS:
        for actor, action, _ in cols:
            if actor == bank:
                prepare(actor, sequence(action), directions, DURATION)
                return
    raise ValueError(f"Unknown hero {bank}")


def caption(name, special):
    if name == "WalkingUpright":
        return "Walk"
    if name == "RaisingToStrangle":
        return "Reach"
    if name == "WaitingUpright":
        return "Ready"
    if name.startswith("Transition"):
        return "Settle" if "Bored" in name else "Stop"
    if "Bored" in name:
        return "Idle"
    return special


def present():
    for title, directions, cols in GROUPS:
        base = row_header(title, "03    /    MOVEMENT IN DETAIL")
        for j, (n, _, special) in enumerate(cols):
            x = 350 + 610 * j
            middle(base, x, 906, label(n), 34)
            middle(base, x, 1018, f"{counts[n]} CLIPS", 20, muted, 1)
        for t in range(DURATION):
            im = base.copy()
            for j, (n, action, special) in enumerate(cols):
                x = 350 + 610 * j
                current = pair(im, n, sequence(action), directions, t, x, 604, DURATION)
                middle(im, x, 966, caption(current, special), 26, gold, 1)
            yield im


if __name__ == "__main__":
    if len(sys.argv) > 1:
        cache(sys.argv[1])
    else:

        def job(n):
            subprocess.run([sys.executable, __file__, n], check=True)

        with concurrent.futures.ThreadPoolExecutor(3) as pool:
            list(pool.map(job, [n for _, _, cols in GROUPS for n, _, _ in cols]))
        encode("heroes", present())
        Path("film/heroes.mp4").replace("Cast.mp4")
