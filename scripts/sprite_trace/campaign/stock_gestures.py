"""Fit the pointing gesture and braced idle, including the transfer between hands."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import unit
from batches import height, reference_height
from crossbow_recovery import _world
from passenger_gear import reach_arm
from reconstruct_bow import _crossbow
from repair_cast import refit
from stock_fall import pose

# Position, forward and limb axis measured from the wood and stirrup in
# sixteen directions. Frame zero keeps the existing two-handed grip.
POINT = {
    1: ((0.64, 28.96, 8.63), (0.817, -0.108, 0.566), (0.575, 0.075, -0.815)),
    2: ((1.56, 29.13, 9.49), (0.85, -0.156, 0.503), (0.515, 0.043, -0.856)),
}
BRACE = {
    1: ((-6.06, 25.9, 4.81), (0.136, -0.659, 0.740), (0.976, 0.218, 0.014)),
    2: ((-5.3, 17.48, 9.3), (-0.10, -0.995, 0.025), (0.824, 0.007, 0.566)),
}
KEYS = {
    "Pointing": [0, 1, 2, 2, 1, 0],
    "Special": [9, 8, 10, 8] * 3,
    "TransitionWaitingUprightSpecial": list(range(9)),
    "TransitionSpecialWaitingUpright": list(range(8, -1, -1)),
}
FREE = {
    3: (-5.0, 32.0, 9.0),
    4: (-5.0, 32.0, 9.0),
    5: (-5.0, 31.0, 8.0),
    6: (-3.0, 34.0, 12.0),
    7: (-2.0, 35.0, 14.0),
    8: (-1.0, 35.0, 14.0),
    9: (-1.0, 35.5, 14.0),
    10: (-1.0, 34.5, 14.0),
}


def hook(bank, clip, actor, tr, original):
    if not bank.startswith("Crossbowman") or len(clip.extras["frames"]) != len(
        KEYS[clip.name]
    ):
        raise ValueError(f"{bank}/{clip.name}")
    size = reference_height(actor.a.asset.extras, np.ptp(actor.v[:, 1]))
    px = height(bank) / size
    n = len(clip.extras["frames"])
    pointing = clip.name == "Pointing"
    for k, i in enumerate(KEYS[clip.name]):
        if not i:
            continue
        world = _world(actor, tr, k)
        center, rot = pose(min(2, i), POINT if pointing else BRACE)
        center /= px
        if pointing:
            left = center + (4.5 * rot[:, 2] - 0.7 * rot[:, 1]) / px
            right = np.array([-5.0, 32.0, 13.5] if i == 1 else [-2.0, 35.0, 21.0]) / px
            pole = [-6.0, -8.0, -6.0]
        else:
            # Advance the support shoulder as the muzzle settles. The
            # trigger hand then leaves the stock for the idle gesture.
            m = world[actor.names["LeftShoulder"], :3, :3]
            q = tr["LeftShoulder", "rotation"]
            change = Rotation.from_euler(
                "y", (-61 if i == 1 else -44 if i == 2 else -55), degrees=True
            ).as_matrix()
            q[k] = Rotation.from_matrix(
                Rotation.from_quat(q[k]).as_matrix() @ m.T @ change @ m
            ).as_quat()
            world = _world(actor, tr, k)
            pole = [-6.0, -6.0, 2.0]
            left = center + rot[:, 2] * {1: 4.7, 2: 2.0}.get(i, -6.8) / px
            right = (
                center - rot[:, 2] * (5.6 if i == 1 else 8.0) / px
                if i <= 2
                else np.array(FREE[i]) / px
            )
        for side, goal, bend in [
            ("Right", right, pole),
            ("Left", left, [6.0, -8.0, -3.0]),
        ]:
            reach_arm(
                actor,
                tr,
                k,
                world,
                actor.transforms(),
                size,
                side,
                goal,
                pole=unit(np.array(bend)),
            )
        tr["Crossbow", "scale"][k] = 0.924
        tr["Crossbow", "translation"][k] = center
        tr["Crossbow", "rotation"][k] = Rotation.from_matrix(rot).as_quat()
    _crossbow(clip.name, tr, n)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    a = p.parse_args()
    if a.src.resolve() == (a.out / a.src.name).resolve():
        p.error("Use a separate output directory")
    a.out.mkdir(parents=True, exist_ok=True)
    refit(a.src, a.out / a.src.name, only=set(KEYS), isolated=True, hook=hook)
