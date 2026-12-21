"""Show the complete buildup, attack and recovery for three equipped heroes."""

import concurrent.futures
import subprocess
import sys
from pathlib import Path

from sequence import pair, prepare
from showfilm import counts, encode, gold, label, middle, muted, row_header

DURATION = 225
DIRECTIONS = (8, 7, 6, 5.25, 5, 5.25, 6, 7, 8)
# The source gestures are short. Extend the draw, guard and release to
# keep the original and rigged hands easy to compare at the game angle.
ACTIONS = {
    "RobinHood": (
        ("TransitionEquipBow", 40, "Equip bow"),
        ("TransitionLoadingBow", 32, "Nock arrow"),
        ("TransitionRaisingBow", 10, "Draw"),
        ("AimingWithBow", 24, "Aim"),
        ("ShootingWithBow", 16, "Release"),
        ("TransitionLoweringBow", 10, "Lower bow"),
        ("TransitionUnequipBow", 34, "Stow bow"),
    ),
    "WillScarlet": (
        ("TransitionRaisingSword", 34, "Draw flail"),
        ("RaisingShield", 20, "Raise shield"),
        ("WaitingShield", 12, "Guard"),
        ("ParryingShield", 18, "Shield block"),
        ("LoweringShield", 22, "Lower shield"),
        ("StrikingRoundRightSword", 42, "Round strike"),
        ("TransitionLoweringSword", 28, "Stow flail"),
    ),
    "LittleJohn": (
        ("TransitionRaisingSword", 32, "Raise staff"),
        ("WaitingSword", -15, "Guard"),
        ("TransitionWaitingSwordParryingSword", 8, "Brace"),
        ("ParryingSword", 21, "Staff parry"),
        ("TransitionParryingSwordWaitingSword", 8, "Recover"),
        ("ParryingLowSword", 32, "Low parry"),
        ("StrikingRightSword", 31, "Counterstrike"),
        ("TransitionLoweringSword", 32, "Lower staff"),
    ),
}


def sequence(bank):
    moves = tuple((action, length) for action, length, _ in ACTIONS[bank])
    rest = DURATION - sum(abs(length) for _, length in moves)
    return (*moves, ("WaitingUpright", -rest))


def cache(bank):
    prepare(bank, sequence(bank), DIRECTIONS, DURATION)


def compare():
    base = row_header("Attack and defense", "03    /    MOVEMENT IN DETAIL")
    captions = {"WaitingUpright": "Ready"}
    for j, (n, moves) in enumerate(ACTIONS.items()):
        x = 350 + 610 * j
        middle(base, x, 906, label(n), 34)
        middle(base, x, 1018, str(counts[n]) + " CLIPS", 20, muted, 1)
        for action, _, caption in moves:
            captions[n, action] = caption
    for t in range(DURATION):
        im = base.copy()
        for j, n in enumerate(ACTIONS):
            x = 350 + 610 * j
            action = pair(im, n, sequence(n), DIRECTIONS, t, x, 604, DURATION)
            caption = (
                captions[action] if action == "WaitingUpright" else captions[n, action]
            )
            middle(im, x, 966, caption, 26, gold, 1)
        yield im


if __name__ == "__main__":
    if len(sys.argv) > 1:
        cache(sys.argv[1])
    else:

        def job(n):
            subprocess.run([sys.executable, __file__, n], check=True)

        with concurrent.futures.ThreadPoolExecutor(3) as pool:
            list(pool.map(job, ACTIONS))
        encode("combat", compare())
        Path("film/combat.mp4").replace("film/comparison.mp4")
