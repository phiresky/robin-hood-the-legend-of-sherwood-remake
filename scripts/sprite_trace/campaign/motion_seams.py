"""Use matching idle sprite frames as transition anchors after motion fitting."""

import argparse
from pathlib import Path

from fidelity import embedded_frames
from finish_cast import run_pass
from repair_cast import tracks_for
from repair_guards import VIEWER


def correspondence(rest, moving):
    """Match the image and both origin offsets in every native direction."""
    if len(rest) != len(moving) or len(rest) < 16:
        return {}
    matches = {}
    for i, frame in enumerate(zip(*moving)):
        for j, anchor in enumerate(zip(*rest)):
            if frame == anchor:
                matches[i] = j
                break
    return matches


def select(bank, actions):
    rest = "WaitingAlerted" if bank.startswith("Guard ") else "WaitingSword"
    enabled = bank.startswith(("Soldier B", "Guard ")) or bank == "Scatlock"
    selected = {
        n
        for n in actions
        if n.startswith("Transition")
        and (rest in n or n in ("TransitionRaisingSword", "TransitionLoweringSword"))
    }

    if bank.startswith("Soldier B"):
        selected.update(actions & {"ParryingSword", "Menacing"})

    def hook(bank, clip, actor, tracks, original):
        ref = next(c for c in actor.a.animations if c.name == rest)
        idle = tracks_for(actor, ref)
        a = embedded_frames(VIEWER, bank, ref.extras["actionId"])
        b = embedded_frames(VIEWER, bank, clip.extras["actionId"])
        anchors = correspondence(a, b)
        if bank.startswith("Soldier B"):
            _brace(clip, actor, tracks, anchors, bank)
        for i, j in anchors.items():
            for key in tracks.keys() & idle.keys():
                tracks[key][i] = idle[key][j]

    return selected if enabled else set(), hook, (rest,)


def _brace(clip, actor, tracks, anchors, bank):
    # The left boot remains forward through the parry and low threat.
    # Avoid swapping the feet at the first key after a matching idle.
    from motion_soldier import _dimensions, _legs
    from refine_guards import hull, refine

    bind, _, px = _dimensions(actor, bank)
    n = len(clip.extras["frames"])
    for k in range(n):
        if k in anchors:
            continue
        if clip.name in {"TransitionRaisingSword", "TransitionLoweringSword"}:
            step = k if clip.name == "TransitionRaisingSword" else n - 1 - k
            if step == 0:
                continue
            ankles = ((-5, 5, -min(10, step * 4)), (5, 5, 5))
        else:
            ankles = ((-6, 5, -10), (5, 5, 5))
        _legs(actor, tracks, k, bind, px, ankles)
        points = hull("Soldier B00", clip.name, k)
        if points is not None:
            refine(actor, tracks, k, px, points, False, False, preserve_hands=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("banks", nargs="+")
    parser.add_argument("--prior", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    for bank in args.banks:
        run_pass(bank, args.prior, args.root, "seam", select)
