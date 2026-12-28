"""Refine a Guard A00 bank after halberd_bank, halberd_roll, spatial_mesh and crown_fit.

Use spatial_mesh with spacing 2.3 and strength 1.35. After this pass run
guard_meal, then uniform_review --halberd --meal --paired --shared-camera
--retexture. The first stage can be resumed from the generated trial GLB.
"""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from arm_swivel import smooth
from carryfit import subset
from guard_bank import solve
from guard_parry import tighten
from halberd_bank import BANK, SIDES, blend, failures
from pixel_guard import _snapshot
from repair_cast import refit, tracks_for
from repair_mounted import _dimensions
from spatial_splat import Renderer


def refine(src, dest):
    a, _ = subset(src, ("",))
    actions = {
        c.name
        for c in a.a.animations
        if not c.name.startswith(
            ("BeingLifted", "BeingDropped", "BeingCarried", "WaitingHidden")
        )
        and c.name not in ("Special", "Hitting")
    }
    _, spans, _, _, props, *_ = _snapshot(src, BANK)
    visible, gaps, _, _ = props["Pole"]
    gpu = Renderer()
    try:

        def fit(bank, c, a, tr, orig):
            steps = (
                14
                if c.name.startswith(("Waiting", "Sleeping", "TransitionSleeping"))
                else 9
            )
            solve(gpu, bank, c, a, tr, steps)
            if ("Pole", "rotation") not in tr:
                return
            px = _dimensions(a, bank)[2]
            for k, (active, gap) in enumerate(
                zip(visible[spans[c.name]], gaps[spans[c.name]], strict=True)
            ):
                if active:
                    tighten(
                        a,
                        tr,
                        k,
                        px,
                        [s for s, g in zip(SIDES, gap, strict=True) if g < 5],
                    )

        refit(src, dest, only=actions, hook=fit)
    finally:
        gpu.close()


def tracks(path):
    actor, _ = subset(path, ("",))
    return {c.name: tracks_for(actor, c) for c in actor.a.animations}


def repair(src, dest, base, bad, second):
    rows, spans, _, _, props, *_ = _snapshot(src, BANK)
    current = tracks(src)

    def fit(bank, c, a, tr, orig):
        px = _dimensions(a, bank)[2]
        n = len(c.extras["frames"])
        row = rows[c.name]
        reason = bad[c.name]
        if second and c.name == "StandingUp":
            path = tr["LeftForeArm", "rotation"]
            path[0] = blend(path[0], path[1], 0.07)
            return
        if "max_deg" in reason:
            if row["joint"] == "Spine02" or (second and row["joint"] == "neck"):
                k = row["frame"]
                path = tr[row["joint"], "rotation"]
                path[k] = blend(path[k], path[k + 1], 0.2)
                tighten(a, tr, k, px)
            elif not c.extras["loop"]:
                smooth(a, tr, c)
        if "drift_px" in reason:
            for key in tr:
                if key[0] == "Hips" or key[0].endswith(("Foot", "Leg", "ToeBase")):
                    tr[key] = base[c.name][key].copy()
            if second and c.name != "TransitionParryingSwordWaitingSword":
                return
        if "Pole grip" in reason and c.name == "StrikingStraightStrongSword":
            for i in range(n):
                tighten(a, tr, i, px)
        if not c.name.startswith("Transition"):
            return
        for entry in (True, False):
            other = row["previous" if entry else "following"]
            if not other:
                continue
            side = "entry" if entry else "exit"
            if row[side + "_relative_px"] < 9.5 and row[side + "_deg"] < 119:
                continue
            j = spans[other].stop - spans[other].start - 1 if entry else 0
            k = 0 if entry else n - 1
            limb = row[side + "_relative_marker"]
            for key in tr:
                if key[1] != "rotation" or key[0] not in (
                    "RightArm",
                    "RightForeArm",
                    "LeftArm",
                    "LeftForeArm",
                    "LeftUpLeg",
                    "LeftLeg",
                    "RightUpLeg",
                    "RightLeg",
                ):
                    continue
                leg = key[0].endswith("Leg")
                if leg and (
                    limb.endswith("Hand") or ("Ladder" in c.name and not second)
                ):
                    continue
                # Preserve the planted foot when approaching a ladder rung.
                if second and leg and not limb.startswith(key[0][:4]):
                    continue
                amount = (0.10 if leg else 0.23) if second else 0.19
                tr[key][k] = blend(tr[key][k], current[other][key][j], amount)
            gap = props["Pole"][1][spans[c.name]][k]
            tighten(a, tr, k, px, [s for s, g in zip(SIDES, gap, strict=True) if g < 2])

    refit(src, dest, only=set(bad), hook=fit)


def run(src, out, root, trial):
    inputs = [root / "models" / f"Guard A0{i}.glb" for i in range(6)]
    dest = out / src.name
    if src.stem != BANK or dest.resolve() in {p.resolve() for p in (src, *inputs)}:
        raise ValueError("Supply the fitted Guard A00 GLB and a separate output")
    out.mkdir(parents=True, exist_ok=True)
    if trial is None:
        trial = out / "trial" / src.name
        trial.parent.mkdir(exist_ok=True)
        if trial.resolve() in {p.resolve() for p in (src, *inputs)}:
            raise ValueError("Trial would overwrite an input")
        refine(src, trial)
    elif trial.name != src.name or trial.resolve() == dest.resolve():
        raise ValueError("Supply a separate trial for the same bank")
    base = tracks(src)
    with TemporaryDirectory(dir=out) as tmp:
        path = trial
        for i in range(2):
            bad = failures(inputs, path)
            if not bad:
                break
            revised = Path(tmp) / str(i) / src.name
            revised.parent.mkdir()
            repair(path, revised, base, bad, i == 1)
            path = revised
        bad = failures(inputs, path)
        stance = tracks(path)["WaitingSword"]

        def exit_parry(bank, c, a, tr, orig):
            for j in ("LeftUpLeg", "LeftLeg"):
                v = tr[j, "rotation"]
                v[1] = blend(v[1], stance[j, "rotation"][0], 0.06)

        final = Path(tmp) / src.name
        refit(
            path,
            final,
            only=set(bad) & {"TransitionParryingSwordWaitingSword"},
            hook=exit_parry,
        )
        errors = failures(inputs, final)
        if errors:
            raise ValueError(errors)
        final.replace(dest)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--root", type=Path, default=Path("../phase2"))
    p.add_argument("--trial", type=Path)
    args = p.parse_args()
    run(args.src, args.out, args.root, args.trial)
