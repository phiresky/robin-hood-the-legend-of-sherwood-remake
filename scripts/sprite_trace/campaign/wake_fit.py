"""Refit the eight-frame waking crouch around the planted equipment."""

from refine_guards import hull, refine
from repair_mounted import _dimensions


def select(bank, actions):
    def hook(bank, clip, actor, tracks, original):
        _, _, px = _dimensions(actor, bank)
        for k in range(len(clip.extras["frames"])):
            target = hull(bank[:-2] + "00", clip.name, k)
            if target is not None:
                refine(actor, tracks, k, px, target, False, False, preserve_hands=True)

    families = ("Guard A", "Guard B", "Soldier A", "Archer", "Crossbowman")
    return actions & {"WakingUp"} if bank.startswith(families) else set(), hook, ()
