"""Join backward falls, unconscious poses and recovery after stock_ladder."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from armfit import align, unit
from batches import height
from carryfit import subset
from guard_bank import solve
from guard_parry import rotate_towards
from halberd import prop_scale
from precision_feet import world
from reconstruct_bow import _crossbow
from repair_cast import refit, tracks_for
from scipy.spatial.transform import Rotation
from spatial_splat import Renderer
from stock_fall import pose
from stock_playback import correct
from stock_rise import PLANT

FALLS = {"FallingBackBow", "FallingBackSword", "FallingBackUpright"}
JOINS = FALLS | {
    "StandingUp",
    "StandingUpBow",
    "StandingUpSword",
    "BeingUnconscious",
    "BeingUnconsciousBow",
    "BeingUnconsciousSword",
}
# Glove centers in sprite pixels after leaving the stock. Warm pixels in
# at least ten facings agree on each target before the hand plants.
PALM_PATH = (
    (11.7, 21.2, 9.5),
    (11, 37.6, 10.7),
    (9.5, 35, 7),
    (8.3, 24, 2),
    (11.6, 11.4, 1.4),
    PLANT,
)
# Center, forward and transverse axes from fitting the wooden limbs
# and stirrup to the sixteen silhouettes on the first two moving keys.
SWEEP = (
    ([-9.28, 16.84, 6.23], [0.047, 0.669, 0.742], [0.937, -0.286, 0.198]),
    ([-5.69, 15.21, 13.66], [0.181, 0.242, 0.953], [0.919, -0.387, -0.076]),
)


def fall(bank, c, a, tr, orig, gpu):
    if len(c.extras["frames"]) != len(PALM_PATH) + 1:
        raise ValueError(c.name)
    px = prop_scale(a, bank)
    bind = a.transforms()
    size = height(bank) / px
    for i, pos in enumerate(PALM_PATH, 1):
        w = world(a, tr, i)
        palm = w[a.names["LeftGrasp"], :3, 3]
        h, f = [a.names["Left" + j] for j in ("Hand", "ForeArm")]
        aim = align(unit(palm - w[h, :3, 3]), unit(np.array(pos) / px - w[f, :3, 3]))
        tr["LeftHand", "rotation"][i] = Rotation.from_matrix(
            w[f, :3, :3].T @ aim @ w[h, :3, :3]
        ).as_quat()
        w = world(a, tr, i)
        palm = w[a.names["LeftGrasp"], :3, 3]
        correct(a, tr, i, px, bind, size, w, "Left", np.array(pos) - palm * px)
        for j, parent in [("ForeArm", "Arm"), ("Arm", "Shoulder"), ("ForeArm", "Arm")]:
            w = world(a, tr, i)
            palm = w[a.names["LeftGrasp"], :3, 3]
            rotate_towards(
                a, tr, i, w, "Left" + j, "Left" + parent, palm, np.array(pos) / px, 0.72
            )
    solve(gpu, bank, c, a, tr, 20)
    for i, pos in enumerate(PALM_PATH, 1):
        w = world(a, tr, i)
        palm = w[a.names["LeftGrasp"], :3, 3]
        correct(a, tr, i, px, bind, size, w, "Left", (np.array(pos) - palm * px) * 0.7)

    _crossbow(c.name, tr, len(c.extras["frames"]))


def join(bank, c, a, tr, orig, donors):
    # The first six source images are identical in the three recoveries.
    # The sword variant previously kept the supporting hand on the stock.
    if c.name == "StandingUpSword":
        for key in tr:
            if key in donors["StandingUpBow"]:
                tr[key][:6] = donors["StandingUpBow"][key][:6]
    i = 6 if c.name.startswith("FallingBack") else 0
    px = prop_scale(a, bank)
    for key in tr:
        if key in donors["FallingBackBow"]:
            tr[key][i] = donors["FallingBackBow"][key][6]
    if c.name.startswith("Standing"):

        for i in [1, 2]:
            pos, R = pose(i - 1, SWEEP)
            m = world(a, tr, i)
            target = pos + R @ np.array([0, 0, -2.5])
            delta = target - m[a.names["RightGrasp"], :3, 3] * px
            correct(a, tr, i, px, a.transforms(), height(bank) / px, m, "Right", delta)
            tr["Crossbow", "translation"][i] = pos / px
            tr["Crossbow", "rotation"][i] = Rotation.from_matrix(R).as_quat()
        # Ease out of the palm plant without changing the next grip.
        key = ("LeftHand", "rotation")
        q, r = Rotation.from_quat(tr[key][[3, 5]])
        target = world(a, tr, 4)[a.names["LeftGrasp"], :3, 3]
        tr[key][4] = (
            q * Rotation.from_rotvec((q.inv() * r).as_rotvec() * 0.5)
        ).as_quat()
        w = world(a, tr, 4)
        delta = (target - w[a.names["LeftGrasp"], :3, 3]) * px
        correct(a, tr, 4, px, a.transforms(), height(bank) / px, w, "Left", delta)
    _crossbow(c.name, tr, len(c.extras["frames"]))


def run(src, out):
    dst = out / src.name
    if src.resolve() == dst.resolve() or src.stem != "Crossbowman00":
        raise ValueError("Use a native Crossbowman00 bank and a separate output")
    with TemporaryDirectory() as tmp:
        first = Path(tmp) / src.name
        gpu = Renderer()
        try:
            refit(src, first, only=FALLS, hook=lambda *args: fall(*args, gpu))
        finally:
            gpu.close()
        actor, _ = subset(first, ("StandingUpBow", "FallingBackBow"))
        donors = {c.name: tracks_for(actor, c) for c in actor.a.animations}
        refit(first, dst, only=JOINS, hook=lambda *args: join(*args, donors))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    run(args.src, args.out)
