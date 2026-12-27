"""Retarget the crossbowman's two-handed threat and parry transitions before curling the fingers."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import align
from batches import height, reference_height
from crossbow_recovery import _world
from passenger_gear import reach_arm
from precision_feet import _place
from reconstruct_bow import _crossbow
from refine_ranged import _grasp
from repair_cast import refit, tracks_for
from stock_fall import pose

# Center, forward and limb axis traced in all sixteen headings. The middle
# frames of entering and leaving Menacing have different aiming angles.
PATH = (
    ((-8.94, 27.91, 7.44), (0.063, -0.068, 0.996), (0.997, 0.04, -0.060)),
    ((-12.44, 26.43, 13.29), (0.045, 0.156, 0.987), (0.950, 0.297, -0.091)),
    ((-6.24, 19.40, 20.77), (0.374, -0.228, 0.899), (0.87, 0.422, -0.254)),
    ((-9.23, 24.64, 14.05), (0.169, -0.099, 0.981), (0.966, 0.212, -0.146)),
    ((-1.67, 33.12, 9.49), (0.794, 0.266, 0.547), (0.569, -0.008, -0.822)),
    ((3.89, 35.57, 4.61), (0.694, 0.473, 0.542), (0.559, 0.121, -0.821)),
    ((3.85, 32.35, 4.56), (0.697, 0.459, 0.551), (0.562, 0.129, -0.817)),
)
KEYS = {
    "Menacing": [2],
    "TransitionWaitingSwordMenacing": [0, 1, 2],
    "TransitionMenacingWaitingSword": [2, 3, 0],
    "TransitionWaitingSwordParryingSword": [4, 5, 6],
    "TransitionParryingSwordWaitingSword": [6, 5, 4],
    "ParryingSword": [6],
}


def hook(bank, clip, actor, tr, original):
    if not bank.startswith("Crossbowman") or len(clip.extras["frames"]) != len(
        KEYS[clip.name]
    ):
        raise ValueError(f"{bank}/{clip.name}")
    size = reference_height(actor.a.asset.extras, np.ptp(actor.v[:, 1]))
    px = height(bank) / size
    n = len(clip.extras["frames"])
    refs = {c.name: tracks_for(actor, c) for c in actor.a.animations}
    for k, i in enumerate(KEYS[clip.name]):
        donor = {
            0: ("TransitionWaitingSwordMenacing", 0),
            2: ("Menacing", 0),
            6: ("ParryingSword", 0),
        }.get(i)
        if donor and donor[0] != clip.name:
            # Endpoints match the same sprites. Anchor the toes from the
            # transition while using the stance for the upper body.
            originalworld = _world(actor, tr, k)
            ref = refs[donor[0]]
            for key in ref.keys() & tr.keys():
                tr[key][k] = ref[key][donor[1]]
            w = _world(actor, tr, k)
            for toe in ("LeftToeBase", "RightToeBase"):
                j = actor.names[toe]
                delta = originalworld[j, :3, 3] - w[j, :3, 3]
                for key, val in _place(actor, w, toe, delta).items():
                    tr[key][k] = val
        if i == 0:
            continue
        world = _world(actor, tr, k)
        # Distribute the reach over the spine and shoulder before elbow IK.
        if i in (1, 2, 3):
            joint = "Spine"
            m = world[actor.names[joint], :3, :3]
            old = Rotation.from_quat(tr[joint, "rotation"][k]).as_matrix()
            adjust = Rotation.from_euler(
                "y", (-20 if i == 2 else -8), degrees=True
            ).as_matrix()
            tr[joint, "rotation"][k] = Rotation.from_matrix(
                old @ m.T @ adjust @ m
            ).as_quat()
            world = _world(actor, tr, k)
            idx = actor.names["LeftShoulder"]
            v = world[actor.names["LeftArm"], :3, 3] - world[idx, :3, 3]
            change = Rotation.from_euler(
                "y", {1: -46, 2: -53, 3: -46}[i], degrees=True
            ).as_matrix()
            desired = align(v, change @ v)
            old = Rotation.from_quat(tr["LeftShoulder", "rotation"][k]).as_matrix()
            m = world[idx, :3, :3]
            tr["LeftShoulder", "rotation"][k] = Rotation.from_matrix(
                old @ m.T @ desired @ m
            ).as_quat()
            world = _world(actor, tr, k)
        center, rot = pose(i, PATH)
        center /= px
        offsets = {
            "Right": ((-6.7 if i == 2 else -5.8) * rot[:, 2] - 0.7 * rot[:, 1]) / px,
            "Left": (
                (1.25 if i == 2 else 2.4 if i < 4 else 3.2) * rot[:, 2]
                - 0.7 * rot[:, 1]
            )
            / px,
        }
        for _ in range(5):
            for side, offset in offsets.items():
                center = _grasp(actor, world, side, center + offset) - offset
        for side, offset in offsets.items():
            reach_arm(
                actor, tr, k, world, actor.transforms(), size, side, center + offset
            )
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
