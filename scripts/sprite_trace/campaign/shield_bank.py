"""Fit and assemble the shared Soldier A motion bank from a campaign workspace."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from archer_bank import fit, select
from carryfit import subset
from guard_bank import solve
from halberd_hands import prop_scale
from pixel_guard import rejected
from pixel_pose import _world
from repair_cast import refit, tracks_for
from shield_fit import fit as shield
from shield_hands import HELD
from spatial_review import review
from spatial_splat import Renderer
from stock_lift import KEYS

BANK = "Soldier A00"
FILE = BANK + ".glb"
SEPARATE = {
    "TransitionRaisingSword",
    "TransitionLoweringSword",
    "TransitionCharging",
    "StrikingRoundLeftSword",
    "StrikingSemiroundLeftSword",
    "BeingStunnedSword",
    "GettingFreeFromWasp",
    "ExtractingArrowSword",
}


def screen(work, root, prior, *, reuse=False):
    src = root / "models" / FILE
    variants = sorted(src.parent.glob("Soldier A0?.glb"))[1:]
    if len(variants) != 5:
        raise ValueError("Expected six Soldier A uniforms")
    trials = []
    for name, count in (("mobile", 12), ("fixed", 9), ("second", 14)):
        out = work / name
        dst = out / FILE
        if not reuse:
            out.mkdir(parents=True, exist_ok=True)
            fit(
                trials[0] if name == "second" else src,
                dst,
                count,
                mobile=name == "mobile",
            )
            review(
                root,
                prior,
                out,
                bank=BANK,
                whole_bank=True,
                facings=(),
                paired=True,
                profile=BANK,
            )
        trials.append(dst)
    dst = work / "screened" / FILE
    dst.parent.mkdir(parents=True, exist_ok=True)
    # Start with the tightest hilt contact and the lowest charging drift.
    select(
        src,
        dst,
        trials,
        final_only=(),
        variants=variants,
        fallback={
            "BeingLiftedPeasantC": variants[0],
            "BeingDroppedPeasantC": variants[0],
            "TransitionCharging": variants[3],
            "TransitionRunningUprightWaitingUpright": variants[0],
        },
    )


def combat(work, root):
    actor, _ = subset(root / "models" / FILE, ("ParryingShield",))
    ref = tracks_for(
        actor, next(c for c in actor.a.animations if c.name == "ParryingShield")
    )
    gpu = Renderer()
    try:

        def apply(bank, c, a, tr, orig):
            if c.name == "ParryingShield":
                for mode in ("rotation", "translation"):
                    tr["Shield", mode] = ref["Shield", mode].copy()
            separate = c.name in SEPARATE
            if separate:
                solve(gpu, bank, c, a, tr, 11, upper_only=True, lock_ends=True)
            shield(bank, c, a, tr, gpu, combat=True, separate=separate)

        dst = work / "combat" / FILE
        dst.parent.mkdir(parents=True, exist_ok=True)
        refit(work / "screened" / FILE, dst, only=set(HELD), hook=apply)
    finally:
        gpu.close()


def passengers(work, root):
    actor, _ = subset(
        work / "lifts" / FILE, ("BeingLifted", "BeingDropped", "BeingCarried")
    )
    lookup = {c.name: tracks_for(actor, c) for c in actor.a.animations}
    if len(lookup) != 6:
        raise ValueError("Expected both passenger sequences")

    def apply(bank, c, a, tr, orig):
        tr.update({key: v.copy() for key, v in lookup[c.name].items()})
        if c.name not in KEYS or 0 not in KEYS[c.name]:
            return
        # The resting hand grazes the hilt at the ground key. Translate
        # scabbard and sword together to retain the closest uniform's contact.
        px = prop_scale(a, bank)
        k = list(KEYS[c.name]).index(0)
        w = _world(a, tr, len(c.extras["frames"]))[k]
        hand = w[a.names["RightHand"], :3, 3]
        fore = w[a.names["RightForeArm"], :3, 3]
        palm = hand * px + 1.8 * (hand - fore) / np.linalg.norm(hand - fore)
        axis = Rotation.from_quat(tr["Sword", "rotation"][k]).as_matrix()[:, 1]
        v = palm - tr["Sword", "translation"][k].astype(float) * px
        delta = v - axis * np.clip(axis @ v, -2.61, 2.61)
        length = np.linalg.norm(delta)
        if length > 3.72:
            for j in ("Sword", "Scabbard"):
                tr[j, "translation"][k] += delta * (1 - 3.72 / length) / px

    dst = work / "combined" / FILE
    dst.parent.mkdir(parents=True, exist_ok=True)
    refit(work / "shape" / FILE, dst, only=set(lookup), hook=apply)
    for src in sorted((root / "models").glob("Soldier A0?.glb")):
        if bad := rejected(src.stem, src, dst):
            raise ValueError(src.stem, bad)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("work", type=Path)
    p.add_argument("stage", choices=("screen", "select", "combat", "passengers"))
    p.add_argument("--root", type=Path, default=Path("../phase2"))
    p.add_argument("--prior", type=Path, default=Path("../inverse"))
    args = p.parse_args()
    if args.stage in ("screen", "select"):
        screen(args.work, args.root, args.prior, reuse=args.stage == "select")
    elif args.stage == "combat":
        combat(args.work, args.root)
    else:
        passengers(args.work, args.root)
