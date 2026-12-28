"""Fit the archer's rightward strikes to the measured bow arc and sliding grips."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation as R

from archer_clearance import native
from archer_contacts import offset
from archer_draw import palm
from archer_melee import relax
from guard_bank import solve
from halberd import prop_scale
from pixel_guard import rejected
from reconstruct_bow import _axes, _put
from repair_cast import refit, tracks_for, validate
from spatial_splat import Renderer
from stock_swing import grip

ROUND = "StrikingRoundRightSword"
SHORT = "StrikingRightSword"
SEMI = "StrikingSemiroundRightSword"
# World center, forward and up from all sixteen headings. Choose the axis
# signs to follow the same physical end of the bow throughout the turn.
POSES = [
    [[1.277, 36.057, 15.128], [0.546, 0.835, 0.062], [-0.754, 0.457, 0.472]],
    [[-9.364, 37.801, 16.505], [0.302, 0.912, 0.278], [-0.923, 0.352, -0.153]],
    [[-20.118, 39.505, 8.887], [0.002, 0.976, 0.216], [-0.668, 0.162, -0.727]],
    [[-26.132, 40.195, -2.629], [-0.163, 0.986, -0.042], [0.12, 0.062, 0.991]],
    [[-18.553, 36.935, 20.042], [0.178, 0.837, 0.518], [-0.981, 0.194, 0.025]],
    [[4.942, 31.107, 34.075], [0.807, 0.533, 0.255], [0.327, -0.043, -0.944]],
    [[18.492, 34.639, 22.241], [0.735, 0.566, -0.372], [0.245, 0.29, 0.925]],
    [[19.294, 41.436, 4.546], [0.051, 0.831, -0.554], [0.493, 0.462, 0.737]],
    [[9.094, 39.957, 15.019], [0.459, 0.806, -0.374], [-0.296, 0.536, 0.791]],
    [[4.542, 30.891, 34.033], [0.792, 0.572, 0.215], [-0.307, 0.069, 0.949]],
    [[5.257, 32.64, 22.025], [0.713, 0.691, 0.116], [-0.451, 0.326, 0.831]],
]
ROUND_KEYS = [0, 1, 2, 3, 4, 5, 5, 6, 7, 8]
SIGNS = [-1, -1, -1, 1, -1, 1, -1, -1, -1, -1, -1]
GRIPS = [
    (-7, 12),
    (-5, 12),
    (-4, 12),
    (-4, 12),
    (-2, 12),
    (2, 17),
    (1, 16),
    (-1, 15),
    (-5, 10),
    (2, 17),
    (-5, 11),
]

KEYS = {ROUND: ROUND_KEYS, SEMI: ROUND_KEYS, SHORT: [0, 1, 2, 3, 3, 4, 9, 10]}


def place(a, tr, i, j, px):
    p, z, y = np.array(POSES[j])
    y *= SIGNS[j]
    rot = R.from_matrix(np.column_stack([np.cross(y, z), y, z]))
    mat = rot.as_matrix()
    desired = rot.apply([offset(d) for d in GRIPS[j]])
    palms = p + desired
    for _ in range(6):
        grip(a, tr, i, px, palms=palms, weapon="Bow", wrist_extension=0.05)
        actual = np.array([palm(a, tr, i, s) * px for s in ("Right", "Left")])
        palms += np.mean(actual - palms, axis=0)
    center = np.mean(actual - desired, axis=0)
    tr["Bow", "rotation"][i] = rot.as_quat()
    tr["Bow", "translation"][i] = center / px
    rest = center / px - 0.129 * 1.78 * mat[:, 2]
    for node, sign in (("Upper string", 1), ("Lower string", -1)):
        tip = rest + sign * 0.356 * 1.78 * mat[:, 1]
        _put(tr, node, i, tip, _axes(rest - tip, mat[:, 0]), [1.75, 0.356, 1.75])


def fit(src, dst, root):
    if src.name != "Archer00.glb" or dst.name != src.name:
        raise ValueError("Expected Archer00 source and destination")
    gpu = Renderer()
    seeds = {}

    def step(b, c, a, tr, orig):
        px = prop_scale(a, b)
        if not seeds:
            for source in a.a.animations:
                if source.name not in (ROUND, SHORT):
                    continue
                t = tracks_for(a, source)
                v = {key: d.copy() for key, d in t.items()}
                solve(gpu, b, source, a, v, 13, mobile=True)
                native(b, source, a, v, t)
                seeds[source.name] = {
                    key: validate(x, key[1], len(source.extras["frames"]), False)
                    for key, x in v.items()
                }
        ids = KEYS[c.name]
        n = len(ids)
        if n != len(c.extras["frames"]) or c.extras["loop"]:
            raise ValueError(c.name)
        for i, j in enumerate(ids):
            donor = ROUND if j < 9 else SHORT
            idx = ROUND_KEYS.index(j) if j < 9 else i
            for key in tr:
                tr[key][i] = seeds[donor][key][idx]
            place(a, tr, i, j, px)
        solve(gpu, b, c, a, tr, 16, mobile=True, toe_weight=36000)
        if c.name == SHORT:
            # Ease the shoulder reversal after the two-key hold.
            key = "LeftShoulder", "rotation"
            q = R.from_quat(tr[key][4:6])
            delta = (q[0].inv() * q[1]).as_rotvec()
            tr[key][5] = (q[1] * R.from_rotvec(-0.27 * delta)).as_quat()
        for i, j in enumerate(ids):
            place(a, tr, i, j, px)
        for side in ("Right", "Left"):
            relax(a, tr, n, side, limit=97, weight=30)
        dest, source = (3, 4) if c.name == SHORT else (6, 5)
        for key in tr:
            tr[key][dest] = tr[key][source]
        native(b, c, a, tr, orig)
        for i, j in enumerate(ids):
            rot = R.from_quat(tr["Bow", "rotation"][i])
            targets = tr["Bow", "translation"][i] * px + rot.apply(
                [offset(d) for d in GRIPS[j]]
            )
            hands = np.stack([palm(a, tr, i, s) * px for s in ("Right", "Left")])
            if not np.all(np.linalg.norm(hands - targets, axis=1) < 0.25):
                raise ValueError(f"{c.name} missed grip at {i}")

    try:
        refit(src, dst, only=set(KEYS), hook=step)
    finally:
        gpu.close()
    for i in range(6):
        old = root / "models" / f"Archer0{i}.glb"
        failures = rejected(old.stem, old, dst)
        if failures:
            raise ValueError(old.stem, failures)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    p.add_argument("--root", type=Path, default=Path("../phase2"))
    args = p.parse_args()
    fit(args.src, args.dst, args.root)
