"""Fit ground interactions with continuous right-hand polearm support."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from carryfit import subset
from guard_bank import solve
from halberd import prop_scale
from pixel_guard import GROUND_REACH
from repair_cast import refit, tracks_for
from spatial_splat import Renderer
from stock_swing import grip

# Left palm in sprite pixels. The fifth pose is a different return reach,
# with the pole lifted higher than at the start of the bend.
PALMS = (None, [-3, 18, 21], [1, 5, 21], [-3, 6, 20], [-4, 17, 19])


def seed(tr, donor, path):
    # The spearman switches to a right-handed support for this family.
    # Supply missing finger tracks and release the old left grip.
    for key, v in donor.items():
        if key not in tr:
            if "Curl" not in key[0]:
                raise ValueError(key)
            tr[key] = np.tile([0.0, 0.0, 0.0, 1.0], (len(path) + 1, 1))
        tr[key][: len(path)] = v[[1 if k == 4 else k for k in path]]
    for key, v in tr.items():
        if key not in donor and "Curl" in key[0]:
            v[:] = [0, 0, 0, 1]


def run(src, dst):
    if src.stem not in ("Guard A00", "Guard B00"):
        raise ValueError(src)
    name = "Searching" if src.stem == "Guard B00" else "DrinkingAle"
    actor, _ = subset(src, (name, "TakingNet"))
    clips = {c.name: tracks_for(actor, c) for c in actor.a.animations}
    donor = clips[name]
    if ("Ale bottle", "scale") in donor:
        raise ValueError("Fit before adding the bottle")
    gpu = Renderer()

    def apply(bank, c, a, tr, orig):
        path = GROUND_REACH[c.name]
        if len(c.extras["frames"]) != len(path):
            raise ValueError(c.name)
        seed(tr, donor, path)
        px = prop_scale(a, bank)
        for rep in range(3):
            if rep:
                solve(gpu, bank, c, a, tr, 10)
            for i, k in enumerate(path):
                if k == 0:
                    continue
                pole, j = (clips["TakingNet"], 5) if k == 4 else (donor, k)
                for kind in ("rotation", "translation"):
                    tr["Pole", kind][i] = pole["Pole", kind][j]
                p = tr["Pole", "translation"][i] * px
                axis = Rotation.from_quat(tr["Pole", "rotation"][i]).as_matrix()[:, 1]
                offset = -7 if k == 4 else -8
                grip(
                    a,
                    tr,
                    i,
                    px,
                    palms=np.array([p + offset * axis, PALMS[k]]),
                    weapon="Pole",
                )
        for key, v in tr.items():
            if key in donor:
                for i, k in enumerate(path):
                    if k == 0:
                        v[i] = donor[key][0]

    try:
        refit(src, dst, only=set(GROUND_REACH), hook=apply, isolated=True)
    finally:
        gpu.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    run(args.src, args.out / args.src.name)
