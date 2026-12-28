"""Fit crossbow combat recoveries and the hand change in the struggle sequence."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation as R

from carryfit import subset
from guard_bank import solve
from halberd import prop_scale
from precision_feet import place_boot
from reconstruct_bow import _crossbow
from repair_cast import refit, tracks_for
from spatial_splat import Renderer
from stock_fall import pose
from stock_swing import grip

# Triangulated stock observations. The parry starts and ends on known
# stances, so only its five interior keys require fitting.
LOW = "ParryingLowSword"
WEAK = "BeingWeakSword"
STRUGGLE = "BeingStrangled"
STOCK = {
    LOW: [
        None,
        [[3.172, 34.449, 10.897], [0.766, 0.344, 0.543], [0.453, 0.31, -0.836]],
        [[3.037, 34.723, 10.873], [0.774, 0.322, 0.545], [0.457, 0.311, -0.833]],
        [[3.5, 40.393, 15.198], [0.861, 0.389, 0.326], [0.372, -0.048, -0.927]],
        [[3.535, 40.381, 15.175], [0.862, 0.392, 0.321], [0.368, -0.05, -0.928]],
        [[-4.991, 34.33, 14.795], [0.522, 0.26, 0.812], [0.844, -0.016, -0.537]],
        None,
    ],
    WEAK: [
        [[-7.474, 24.478, 6.06], [0.221, -0.287, 0.932], [0.963, 0.214, -0.162]],
        [[-5.214, 21.413, 3.876], [0.338, -0.531, 0.776], [0.929, 0.317, -0.188]],
        [[-6.753, 21.275, 4.916], [0.338, -0.524, 0.782], [0.928, 0.322, -0.186]],
        [[-7.892, 21.114, 5.863], [0.314, -0.52, 0.794], [0.937, 0.302, -0.174]],
        [[-9.166, 21.118, 6.947], [0.305, -0.52, 0.798], [0.941, 0.295, -0.167]],
        [[-7.871, 21.133, 5.885], [0.315, -0.522, 0.793], [0.938, 0.301, -0.175]],
        [[-6.753, 21.275, 4.916], [0.338, -0.524, 0.782], [0.928, 0.322, -0.186]],
        [[-4.787, 21.498, 3.865], [0.32, -0.538, 0.78], [0.937, 0.299, -0.178]],
        [[-7.371, 24.458, 6.048], [0.215, -0.284, 0.934], [0.964, 0.212, -0.158]],
    ],
    STRUGGLE: [
        None,
        [[-2.043, 29.36, 4.467], [0.619, 0.028, 0.785], [0.771, -0.21, -0.601]],
        [[-2.555, 27.483, -1.387], [0.549, 0.307, 0.777], [0.791, -0.49, -0.366]],
        [[-3.712, 29.631, -3.187], [0.492, 0.462, 0.738], [0.759, -0.642, -0.105]],
        [[-4.82, 31.313, -5.352], [0.498, 0.577, 0.647], [0.651, -0.742, 0.161]],
        [[-6.08, 32.911, -3.781], [0.518, 0.645, 0.561], [0.487, -0.762, 0.427]],
        [[-7.192, 34.794, -2.665], [0.53, 0.676, 0.512], [0.293, -0.712, 0.638]],
        [[-7.792, 37.584, -1.536], [0.482, 0.657, 0.579], [0.065, -0.686, 0.725]],
        [[-7.741, 36.47, 2.143], [0.376, 0.502, 0.779], [-0.045, -0.83, 0.556]],
        [[-7.093, 27.287, 9.21], [0.413, 0.02, 0.911], [0.041, -0.999, 0.003]],
        None,
        None,
    ],
}

# The boots lift independently. The repeated peak coincides with the
# parry event and the left boot comes down before the right.
STAND = ((-6, 0, 2.4), (8.6, 0, 4))
BOOTS = [
    STAND,
    ((-5, 1.6, 5.4), (6, 5, 6)),
    ((-5, 1.6, 5.4), (6, 5, 6)),
    ((-5, 17, 11), (6, 14, 10)),
    ((-5, 17, 11), (6, 14, 10)),
    ((-6, 10, 9), (8.4, 1.1, 4)),
    STAND,
]

FREE = {
    3: [8, 28, -1],
    4: [9, 31, -5],
    5: [11, 32, -3],
    6: [10, 33, 1],
    7: [10, 31, 1],
    8: [9, 27, 0],
    9: [11, 21, 3],
}


def fit(bank, c, a, tr, orig, gpu):
    px = prop_scale(a, bank)
    n = len(c.extras["frames"])
    if n != len(STOCK[c.name]):
        raise ValueError(c.name)
    donors = {
        LOW: {0: ("ParryingSword", 0), 6: ("WaitingAlerted", 0)},
        WEAK: {},
        STRUGGLE: {
            0: ("WaitingUpright", 0),
            10: ("TransitionWaitingUprightWaitingAlerted", 2),
            11: ("TransitionWaitingUprightWaitingAlerted", 1),
        },
    }[c.name]
    refs = {
        d.name: tracks_for(a, d)
        for d in a.a.animations
        if d.name in {name for name, _ in donors.values()}
    }
    for rep in range(5 if c.name == STRUGGLE else 4):
        if rep:
            solve(gpu, bank, c, a, tr, 10 if c.name == WEAK else 14)
        for i in range(n):
            if i in donors:
                name, k = donors[i]
                for key in tr:
                    tr[key][i] = refs[name][key][k]
                continue
            p, r = pose(i, STOCK[c.name])
            tr["Crossbow", "translation"][i] = p / px
            tr["Crossbow", "rotation"][i] = R.from_matrix(r).as_quat()
            if c.name == STRUGGLE:
                struggle(a, tr, i, px, p, r)
                continue
            grip(a, tr, i, px, (-4, 3), (0.025, 0.55))
            for j, side in enumerate(("Right", "Left")):
                goal = (BOOTS[i] if c.name == LOW else STAND)[j]
                direction = (
                    [(-2, 2)[j], -3, 3] if goal[1] < 1 else [(-1, 1)[j], -5, 1.3]
                )
                place_boot(a, tr, i, side, goal, px, direction)
    repeated = {
        LOW: [(2, 1), (4, 3)],
        WEAK: [(8 - i, i) for i in range(4)],
        STRUGGLE: [],
    }
    for k, i in repeated[c.name]:
        for v in tr.values():
            v[k] = v[i]

    _crossbow(c.name, tr, n)


def struggle(a, tr, i, px, p, r):
    if i in FREE:
        grip(
            a,
            tr,
            i,
            px,
            palms=np.array(
                [p + r[:, 2] * [0, 0, 0, 5, 6, 6.6, 6.6, 6.6, 6.6, 6.6][i], FREE[i]]
            ),
        )
    else:
        grip(a, tr, i, px, (-4, 4), (0.02, 0.4))
    rear = (-6.3, 1 if i in (1, 9) else 0, [0, -1, -7, -7, -7, -7, -7, -7, -7, -3][i])
    front = ([8, 8, 8, 7, 6, 6, 7, 8, 8, 8][i], 0, [4, 4, 4, 2, 0, 0, 2, 3, 4, 4][i])
    place_boot(a, tr, i, "Right", rear, px, [-1, -3, 3])
    place_boot(a, tr, i, "Left", front, px, [2, -3, 3])


def run(src, dst):
    if not src.stem.startswith("Crossbowman"):
        raise ValueError(src)
    with TemporaryDirectory() as temp:
        path = Path(temp) / src.name
        gpu = Renderer()
        try:
            refit(src, path, only=set(STOCK), hook=lambda *args: fit(*args, gpu))
        finally:
            gpu.close()
        actor, _ = subset(path, tuple(STOCK))
        poses = {c.name: tracks_for(actor, c) for c in actor.a.animations}

    # All twelve keys match in every direction. Keep the two event lists.
    def copy(bank, c, a, tr, orig):
        donor = poses[STRUGGLE if c.name == "Placeholder155" else c.name]
        for key in tr:
            tr[key][:] = donor[key]

    refit(src, dst, only=set(STOCK) | {"Placeholder155"}, hook=copy)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    run(args.src, args.out / args.src.name)
