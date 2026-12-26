"""Audit the residual ladder, equipment, recovery and combat discrepancies."""

import argparse
from pathlib import Path

from carryfit import subset
from finish_cast import run_pass
from repair_cast import tracks_for
from revisit_ladder import LADDER

NOBLES = {"Guisbourne", "sherif", "Sherif"}
HEROES = {"WillScarlet", "Stuteley", "LadyMarian", "RobinTown"}
REACTIONS = {"BeingStrangled", "Placeholder155"}


def revisit(bank, prior, root, baseline):
    def select(bank, actions):
        names = set()
        if (
            "TransitionWaitingUprightClimbingLadderDownAlerted" in actions
            and not bank.startswith("Knight")
        ):
            names.update(LADDER)
        if bank in NOBLES:
            names.update(("TransitionCharging", "WakingUp", "ExecutingSword"))
        if bank in HEROES:
            names.add("ExecutingSword")
            if bank == "RobinTown":
                names.update(a for a in actions if a.endswith("Crenel"))
        if bank.startswith("Guard "):
            names.update(
                ("BeingLiftedPeasantC", "BeingCarriedPeasantC", "BeingDroppedPeasantC")
            )
        if bank.startswith("Guard B"):
            names.update(REACTIONS)
        if bank.startswith(("Archer", "Crossbowman")):
            names.update(("Sitting", "ExtractingArrowBow"))
        if bank == "MerryManBow":
            names.add("StrikingStraightStrongSword")

        def hook(bank, clip, actor, tracks, original):
            action = clip.name
            if action in LADDER:
                from revisit_ladder import repair

                repair(bank, action, actor, tracks)
                if bank == "Scatlock":
                    from revisit_ladder import axe

                    axe(bank, action, actor, tracks)
                    return
                if bank.startswith("Soldier B"):
                    from revisit_ladder import greatsword

                    greatsword(bank, action, actor, tracks)
                    return
                if bank.startswith("Soldier A"):
                    from revisit_shield import repair
                elif bank.startswith("Crossbowman"):
                    from revisit_stock import repair
                else:
                    return
            elif action in REACTIONS:
                # The earlier reaction has cleaner pole contact at rest.
                # Preserve the measured stagger in the middle.
                ref, _ = subset(baseline / "models" / (bank + ".glb"), (action,))
                keys = tracks_for(
                    ref, next(c for c in ref.a.animations if c.name == action)
                )
                for key, track in tracks.items():
                    track[[0, 1, 10, 11]] = keys[key][[0, 1, 10, 11]]
                return
            elif bank in NOBLES:
                from revisit_nobles import repair
            elif bank in HEROES:
                from revisit_heroes import repair
            elif bank.startswith("Guard "):
                from revisit_guards import repair
            else:
                from revisit_ranged import repair
            repair(bank, action, actor, tracks)

        return names & actions, hook, ("WaitingUpright",)

    run_pass(bank, prior, root, "revisit", select)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("banks", nargs="+")
    for key in ("prior", "root", "baseline"):
        parser.add_argument("--" + key, required=True, type=Path)
    args = parser.parse_args()
    for bank in args.banks:
        revisit(bank, args.prior, args.root, args.baseline)
