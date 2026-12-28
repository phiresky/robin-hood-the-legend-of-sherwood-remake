"""Fit selected guard and crossbow transitions after the equipment pass."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation as R

from carryfit import subset
from guard_bank import solve
from halberd import prop_scale
from pixel_guard import rejected
from repair_cast import refit, tracks_for
from spatial_splat import Renderer
from stock_playback import world_matrices
from stock_swing import grip

# Selected against the previous fit with separate tests for each weapon.
# A common transition name can have different poses and contact timing.
CLIPS = {
    "Guard A00": [
        "TransitionCharging",
        "TransitionClimbingLadderDownWaitingUpright",
        "TransitionClimbingLadderDownWaitingUprightAlerted",
        "TransitionMenacingWaitingSword",
        "TransitionParryingSwordWaitingSword",
        "TransitionRaisingSword",
        "TransitionRunningAlertedWaitingAlerted",
        "TransitionWaitingAlertedRunningAlerted",
        "TransitionWaitingCrouchedClimbingLadderDown",
        "TransitionWaitingSwordMenacing",
        "TransitionWaitingSwordParryingSword",
        "TransitionWaitingUprightClimbingLadderDownAlerted",
        "TransitionWaitingUprightClimbingLadderUp",
        "TransitionWaitingUprightClimbingLadderUpAlerted",
        "TransitionWaitingUprightRunningUpright",
        "TransitionWaitingUprightWalkingUpright",
        "TransitionWalkingUprightRunningUpright",
        "TransitionWalkingUprightWaitingUpright",
    ],
    "Guard B00": [
        "TransitionMenacingWaitingSword",
        "TransitionRunningAlertedWalkingAlerted",
        "TransitionSittingWaitingUpright",
        "TransitionSpecialWaitingUpright",
        "TransitionWaitingAlertedRunningAlerted",
        "TransitionWaitingAlertedWalkingAlerted",
        "TransitionWaitingSwordMenacing",
        "TransitionWaitingUprightRunningUpright",
        "TransitionWaitingUprightSitting",
        "TransitionWaitingUprightSpecial",
        "TransitionWaitingUprightWalkingUpright",
        "TransitionWalkingAlertedRunningAlerted",
        "TransitionWalkingUprightRunningUpright",
    ],
    "Crossbowman00": [
        "TransitionCharging",
        "TransitionSittingWaitingUpright",
        "TransitionWaitingAlertedRunningAlerted",
        "TransitionWaitingCrouchedClimbingLadderDown",
        "TransitionWaitingUprightClimbingLadderDownAlerted",
        "TransitionWaitingUprightSitting",
        "TransitionWalkingAlertedRunningAlerted",
        "TransitionWalkingAlertedWaitingAlerted",
        "TransitionWalkingUprightWaitingUpright",
    ],
}


def pole_grips(bank, c, a, tr):
    """Project closed palms onto the shaft while preserving open hand poses."""
    px = prop_scale(a, bank)
    lo, hi = (-23.6, 23.1) if bank == "Guard B00" else (-32.6, 15.6)
    w = world_matrices(a, tr)
    sides = ("Right", "Left")
    for k in range(len(c.extras["frames"])):
        hold = np.array(
            [
                (s + "Curl1", "rotation") in tr
                and R.from_quat(tr[s + "Curl1", "rotation"][k]).magnitude() > 0.5
                for s in sides
            ]
        )
        if not hold.any():
            continue
        axis = R.from_quat(tr["Pole", "rotation"][k]).as_matrix()[:, 1]
        origin = tr["Pole", "translation"][k] * px
        target = np.array([w[k, a.names[s + "Grasp"], :3, 3] for s in sides]) * px
        d = np.clip((target - origin) @ axis, lo, hi)
        target[hold] = origin + d[hold, None] * axis
        grip(a, tr, k, px, palms=target, weapon="Pole")


def fit(src, dst, root):
    bank = src.stem
    if bank not in CLIPS or src.name != dst.name:
        raise ValueError(
            "Expected matching Guard A00, Guard B00 or Crossbowman00 paths"
        )
    selected = set(CLIPS[bank])
    with TemporaryDirectory() as work:
        candidate = Path(work) / src.name
        gpu = Renderer()

        def step(b, c, a, tr, orig):
            solve(gpu, b, c, a, tr, 14, mobile=True)

        try:
            refit(src, candidate, only=selected, hook=step)
        finally:
            gpu.close()
        actor, _ = subset(candidate, tuple(selected))
        data = {
            c.name: tracks_for(actor, c)
            for c in actor.a.animations
            if c.name in selected
        }
        if data.keys() != selected:
            raise ValueError(selected - data.keys())

        def apply(b, c, a, tr, orig):
            tr.update({k: v.copy() for k, v in data[c.name].items()})
            if b.startswith("Guard"):
                pole_grips(b, c, a, tr)

        refit(src, dst, only=selected, hook=apply)
    for i in range(6):
        base = root / "models" / f"{bank[:-2]}0{i}.glb"
        failures = rejected(base.stem, base, dst)
        if failures:
            raise ValueError(base.stem, failures)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    p.add_argument("--root", type=Path, default=Path("../phase2"))
    args = p.parse_args()
    fit(args.src, args.dst, args.root)
