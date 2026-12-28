"""Restore spear direction for the Guard B ladder, run and hit after guard_sweep.py."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation

from arm_swivel import smooth
from carryfit import subset
from guard_bank import BANK, solve
from guard_parry import tighten
from pixel_guard import _snapshot, rejected, spear_trace
from precision_feet import world
from repair_cast import refit, tracks_for
from repair_mounted import _dimensions, _hand
from spatial_splat import Renderer

LADDER = "TransitionWaitingUprightClimbingLadderDownAlerted"
DESCENT = "TransitionWaitingCrouchedClimbingLadderDown"
SLOW = "TransitionRunningAlertedWalkingAlerted"
FAST = "TransitionWalkingAlertedRunningAlerted"
HIT = "Hitting"
LENGTHS = {LADDER: 9, SLOW: 3, HIT: 7}


def reverse(tr, k):
    q = tr["Pole", "rotation"]
    rot = Rotation.from_quat(q[k]) * Rotation.from_rotvec([np.pi, 0, 0])
    q[k] = rot.as_quat()


def grip(a, tr, k, dimensions, right, left, shift=0):
    bind, h, px = dimensions
    axis = Rotation.from_quat(tr["Pole", "rotation"][k]).as_matrix()[:, 1]
    pos = tr["Pole", "translation"][k]
    pos -= axis * shift / px
    for side, amount in (("Right", right), ("Left", left)):
        target = pos + amount * axis / px
        _hand(a, bind, world(a, tr, k), h, tr, k, side, target)


def lean(a, tr, rotation):
    m = world(a, tr, 2)
    parent = m[a.names["Hips"], :3, :3]
    goal = rotation.as_matrix() @ m[a.names["Spine02"], :3, :3]
    local = np.linalg.solve(parent, goal)
    tr["Spine02", "rotation"][2] = Rotation.from_matrix(local).as_quat()


def hit(gpu, a, tr, clip, dimensions):
    px = dimensions[2]
    for k in range(7):
        if k >= 2:
            reverse(tr, k)
            grip(a, tr, k, dimensions, -16, -2)
        else:
            grip(a, tr, k, dimensions, -10, 7)
        tighten(a, tr, k, px)
    solve(gpu, BANK, clip, a, tr, 12)
    # Bring the shoulder forward to reach the trailing grip at full extension.
    lean(a, tr, Rotation.from_euler("yx", [45, 21], degrees=True))
    grip(a, tr, 2, dimensions, -14, 1)
    for _ in range(3):
        tighten(a, tr, 2, px)
    solve(gpu, BANK, clip, a, tr, 10)
    lean(a, tr, Rotation.from_euler("x", 4, degrees=True))
    for k in range(7):
        for _ in range(4):
            tighten(a, tr, k, px)
    for key in tr:
        tr[key][3] = tr[key][4]
    smooth(a, tr, clip)


def fit(src, dst, gpu):
    actor, _ = subset(src, (DESCENT, FAST))
    donors = {c.name: tracks_for(actor, c) for c in actor.a.animations}

    def apply(bank, c, a, tr, original):
        if len(c.extras["frames"]) != LENGTHS[c.name]:
            raise ValueError(c.name)
        if c.name == LADDER:
            # Only the entry pose differs from the crouched descent.
            for key in tr:
                tr[key][1:9] = donors[DESCENT][key][1:9]
        elif c.name == SLOW:
            dimensions = _dimensions(a, bank)
            for key in tr:
                tr[key][1] = donors[FAST][key][0]
            reverse(tr, 0)
            grip(a, tr, 0, dimensions, -6, 7, shift=6)
            solve(gpu, bank, c, a, tr, 18)
            for k in range(3):
                tighten(a, tr, k, dimensions[2])
        else:
            hit(gpu, a, tr, c, _dimensions(a, bank))

    refit(src, dst, only=set(LENGTHS), hook=apply)


def run(src, out, models):
    dst = out / src.name
    if src.stem != BANK or dst.resolve() in (src.resolve(), (models / src.name).resolve()):
        raise ValueError("Use a Guard B00 GLB and a separate output directory")
    out.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=out) as folder:
        candidate = Path(folder) / src.name
        gpu = Renderer()
        try:
            fit(src, candidate, gpu)
        finally:
            gpu.close()
        _, spans, _, _, props, *_ = _snapshot(candidate, BANK)
        visible, gaps, _, tips = props["Pole"]
        for name in (LADDER, HIT):
            s = spans[name]
            if not spear_trace(name, visible[s], gaps[s], tips[s]):
                raise ValueError(f"{name} lost grip or spear direction")
        s = spans[SLOW]
        if not visible[s].all() or gaps[s].max() > 2 or np.any(tips[s, 1, 2] <= tips[s, 0, 2]):
            raise ValueError("Wrong spear grip or direction during deceleration")
        for path in [src, *(models / f"Guard B0{i}.glb" for i in range(6))]:
            errors = rejected(path.stem, path, candidate)
            if errors:
                raise ValueError(path, errors)
        candidate.replace(dst)
        candidate.with_suffix(".json").replace(dst.with_suffix(".json"))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--models", type=Path, default=Path("../phase2/models"))
    args = p.parse_args()
    run(args.src, args.out, args.models)
