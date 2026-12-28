"""Fit Guard A's lifts and strong forward thrust after guard_meal.py."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from arm_swivel import smooth
from carryfit import subset
from guard_bank import solve
from guard_parry import tighten
from guard_turn import grip
from halberd_bank import BANK, SIDES, failures
from inverse_lift import LIFT as OTHER
from inverse_pose import hook
from lift_john import LIFT, PHASES
from paired_depth import carrier_depths
from pixel_guard import _snapshot, halberd_release
from precision_feet import _place, world
from repair_cast import refit, tracks_for
from repair_mounted import _dimensions, _hand
from sequence_pair import RAISE
from spatial_splat import Renderer

PHASES_OTHER = {
    OTHER: (0, 1, 2),
    "BeingDroppedPeasantC": (2, 1, 0),
    "BeingCarriedPeasantC": (2,),
}
THRUST = "StrikingStraightStrongSword"


def strike(gpu, c, a, tr):
    if len(c.extras["frames"]) != 5:
        raise ValueError(c.name)
    dims = _dimensions(a, BANK)
    px = dims[2]
    targets = [(-10, 10), (-13, 2), (-19, -1), (-19, -1), (-17, 2)]

    def plant():
        for k, z in enumerate([5, 12, 19, 19, 11]):
            for side, p in [("Right", [-4, 4, -1]), ("Left", [4, 4, z])]:
                m = world(a, tr, k)
                delta = np.array(p) / px - m[a.names[side + "Foot"], :3, 3]
                for key, q in _place(a, m, side + "ToeBase", delta).items():
                    tr[key][k] = q

    plant()
    for k, target in enumerate(targets):
        grip(a, tr, k, dims, *target)
        tighten(a, tr, k, px)
    solve(gpu, BANK, c, a, tr, 16)
    plant()
    solve(gpu, BANK, c, a, tr, 5)
    for k in range(5):
        for _ in range(6):
            tighten(a, tr, k, px)
    for key in tr:
        tr[key][3] = tr[key][2]
    smooth(a, tr, c)


def position(a, tr, stage):
    dims = _dimensions(a, BANK)
    bind, h, px = dims
    if stage == 1:
        # Keep the trailing boot distinct at pickup. The torso rolls over
        # the carrier as both feet leave the ground.
        for i, p in enumerate(
            [(-26, 5, 0), (-18, 26, 3), (-19, 41, 7), (-18, 49, 0), (-6, 61, 1)]
        ):
            # Only the departure from the ground needs the full correction.
            # Elsewhere keep the fitted motion under the carrier occlusion.
            hips = world(a, tr, i)[a.names["Hips"]]
            weight = 1.0 if i == 1 else 0.01
            tr["Hips", "translation"][i] += (
                weight * (np.array(p) / px - hips[:3, 3]) / np.linalg.norm(hips[:3, 1])
            )
        for k, pair in enumerate(
            [
                ((-33, 3, 25), (-17, 5, 26)),
                ((-24, 4, 19), (-14, 7, 17)),
                ((-24, 15, 9), (-14, 15, 9)),
                ((-23, 30, -12), (-13, 28, -13)),
                ((-10, 44, -21), (5, 44, -24)),
            ]
        ):
            for side, p in zip(SIDES, pair, strict=True):
                m = world(a, tr, k)
                delta = np.array(p) / px - m[a.names[side + "Foot"], :3, 3]
                for key, q in _place(a, m, side + "ToeBase", delta).items():
                    tr[key][k] = q
            if k in (0, 2, 3):
                grip(a, tr, k, dims, *{0: (5, 16), 2: (5, 18), 3: (6, 14)}[k])

    if stage == 2:
        # The supporting hand lets go in the middle and at the final hold.
        for k, r, l in [(1, 7, 11), (2, 9, 16), (3, 7, 12), (4, 4, 10)]:
            grip(a, tr, k, dims, r, l)
        _hand(a, bind, world(a, tr, 4), h, tr, 4, "Left", np.array([-5.7, 36, 13]) / px)
        _hand(a, bind, world(a, tr, 2), h, tr, 2, "Left", np.array([-2, 37, 23]) / px)


def optimize(gpu, a, clip, tr, gaps, depths, *, bank=BANK):
    spear = bank == "Guard B00"
    fixed = {key: x.copy() for key, x in tr.items() if key[0] == "Pole"}
    px = _dimensions(a, bank)[2]
    stack = None

    def loss(points, weights, masks):
        nonlocal stack
        if stack is None:
            stack = masks.copy()
            if stack.shape[-1] % 4:
                stack = np.pad(stack, ((0, 0), (0, 0), (1, 1), (1, 1)))
            pad = (depths.shape[-1] - stack.shape[-1]) // 2
            if pad < 0:
                raise ValueError("Carrier canvas too small")
            keep = slice(pad, pad + stack.shape[-1])
            hidden = np.roll(depths > -1e8, -4, axis=1)[:, :, keep, keep]
            stack[hidden & (stack == 0)] = -1
        return gpu(points, weights, stack)

    for stage, steps in enumerate((17,) if spear else (24, 22, 10)):
        if not spear and clip.name == LIFT:
            position(a, tr, stage)
        for _ in range(steps):
            hook(
                bank,
                clip,
                a,
                tr,
                {key: v.copy() for key, v in tr.items()},
                loss=loss,
                short_transition=True,
            )
        for key, v in fixed.items():
            tr[key][:] = v
        for k, g in enumerate(gaps):
            release = stage == 2 and clip.name == LIFT and k in (2, 4)
            held = [
                s
                for s, gap in zip(SIDES, g, strict=True)
                if gap < (2.65 if spear else 5) and not (s == "Left" and release)
            ]
            for _ in range(3 if stage == 0 and not spear else 9):
                tighten(a, tr, k, px, held)
        smooth(a, tr, clip)
        if spear:
            for key, v in fixed.items():
                tr[key][:] = v


def fit(src, dest, root, prior, gpu, *, bank=BANK):
    if bank not in (BANK, "Guard B00"):
        raise ValueError(bank)
    _, spans, _, _, props, *_ = _snapshot(src, bank)
    a, _ = subset(src, ("BeingLifted",))
    solved = {}
    for clip in a.a.animations:
        if clip.name not in (LIFT, OTHER):
            continue
        tr = {k: v.copy() for k, v in tracks_for(a, clip).items()}
        carrier = "LittleJohn" if clip.name == LIFT else "MerryManC"
        depths = np.array(carrier_depths(root, prior, carrier, RAISE))
        if len(clip.extras["frames"]) != len(depths):
            raise ValueError(clip.name)
        optimize(
            gpu, a, clip, tr, props["Pole"][1][spans[clip.name]], depths, bank=bank
        )
        solved[clip.name] = tr

    def apply(bank, c, a, tr, orig):
        if c.name == THRUST:
            strike(gpu, c, a, tr)
            return
        mode = LIFT if c.name in PHASES else OTHER
        phases = (PHASES if mode == LIFT else PHASES_OTHER)[c.name]
        for key, x in solved[mode].items():
            tr[key] = x[[*phases, phases[-1]]].copy()

    actions = set(PHASES) | set(PHASES_OTHER)
    if bank != BANK:
        refit(src, dest, only=actions, hook=apply)
        return
    refit(src, dest, only=actions | {THRUST}, hook=apply)
    _, spans, _, _, props, *_ = _snapshot(dest, BANK)
    shown, gaps, _, _ = props["Pole"]
    for name in PHASES:
        if not halberd_release(name, shown[spans[name]], gaps[spans[name]]):
            raise ValueError(f"{name} lost contact or missed release")
    if np.max(gaps[spans[THRUST]]) > 2:
        raise ValueError("Loose thrust grip")


def run(src, out, root, prior):
    dest = out / src.name
    inputs = [root / "models" / f"Guard A0{i}.glb" for i in range(6)]
    if src.stem != BANK or dest.resolve() in {p.resolve() for p in (src, *inputs)}:
        raise ValueError("Use a Guard A00 GLB and a separate output")
    out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out) as folder:
        trial = Path(folder) / src.name
        gpu = Renderer()
        try:
            fit(src, trial, root, prior, gpu)
        finally:
            gpu.close()
        bad = failures(inputs, trial)
        if bad:
            raise ValueError(bad)
        trial.replace(dest)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--root", type=Path, default=Path("../phase2"))
    p.add_argument("--prior", type=Path, default=Path("../inverse"))
    args = p.parse_args()
    run(args.src, args.out, args.root, args.prior)
