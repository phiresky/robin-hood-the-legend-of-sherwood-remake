"""Fit the archer's bow in close combat and during both passenger sequences."""

import argparse
from pathlib import Path

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation as R

from archer_contacts import offset
from archer_draw import palm
from armfit import align
from carryfit import subset
from halberd import prop_scale
from lift_john import PHASES
from precision_feet import place_boot, world
from reconstruct_bow import _axes, _put
from repair_cast import refit, tracks_for
from stock_lift import KEYS
from stock_playback import world_matrices
from stock_swing import grip

# Center, forward and up from multiview fits of the curved bow.
TARGETS = {
    "StrikingRoundLeftSword": [
        [[1.25, 36.207, 15.079], [0.532, 0.846, 0.045], [-0.758, 0.452, 0.471]],
        [[8.029, 35.543, 8.169], [0.765, 0.381, 0.52], [0.362, -0.921, 0.142]],
        [[16.889, 37.526, 1.186], [0.43, -0.181, -0.884], [0.025, 0.982, -0.19]],
        [[18.627, 34.037, -5.387], [0.064, -0.788, -0.612], [-0.343, 0.559, -0.755]],
        [[15.489, 34.269, 14.645], [0.394, -0.494, 0.775], [0.902, 0.368, -0.224]],
        [[-1.908, 32.474, 30.783], [-0.625, -0.772, 0.117], [0.329, -0.124, 0.936]],
        [[-2.03, 32.606, 25.363], [-0.904, -0.427, -0.002], [-0.04, 0.089, -0.995]],
        [[-14.717, 40.654, 23.806], [-0.755, -0.652, -0.067], [0.186, -0.115, -0.976]],
        [[-22.939, 46.427, 9.504], [-0.762, -0.609, -0.221], [-0.537, 0.403, 0.741]],
        [[-10.443, 38.614, 15.41], [0.833, 0.43, 0.347], [0.501, -0.853, -0.146]],
    ],
    "StrikingStraightStrongSword": [
        [[2.066, 35.867, 14.63], [0.554, 0.831, 0.052], [-0.746, 0.468, 0.474]],
        [[-1.97, 39.294, 10.488], [0.313, 0.915, -0.252], [0.908, -0.367, -0.202]],
        [[-4.982, 39.27, 0.459], [0.263, 0.71, -0.653], [-0.935, 0.355, 0.009]],
        [[-5.208, 37.106, 13.95], [0.062, 0.998, 0.028], [-0.994, 0.059, 0.089]],
        [[2.17, 40.861, 23.056], [-0.243, 0.649, 0.721], [0.732, -0.365, 0.576]],
        [[8.368, 35.91, 13.811], [0.517, 0.827, -0.221], [0.272, 0.086, 0.959]],
        [[0.32, 35.943, 22.67], [0.448, 0.8, 0.399], [0.88, -0.316, -0.354]],
    ],
    "Hitting": [
        [[-5.652, 28.573, 10.79], [-0.524, -0.636, 0.566], [0.746, -0.664, -0.056]],
        [[3.342, 34.299, -2.315], [0.87, 0.396, 0.294], [-0.238, 0.859, -0.453]],
        [[-10.043, 32.693, 8.123], [-0.743, -0.158, 0.65], [-0.314, 0.94, -0.13]],
        [[5.739, 29.648, -2.461], [0.894, 0.272, -0.357], [0.055, -0.857, -0.513]],
        [[6.033, 29.46, -1.19], [0.733, 0.441, -0.518], [0.01, -0.768, -0.641]],
        [[8.871, 33.747, 2.42], [0.871, 0.245, 0.426], [0.394, -0.865, -0.31]],
        [[12.417, 27.381, 12.85], [0.547, -0.26, 0.796], [-0.447, 0.713, 0.54]],
        [[6.81, 37.538, 3.401], [0.335, 0.392, 0.857], [0.541, -0.825, 0.166]],
    ],
    "BeingLiftedPeasantC": [
        [[-24.618, 36.882, -0.504], [-0.001, 0.788, 0.616], [0.18, 0.606, -0.775]],
        [[1.588, 47.204, 0.06], [0.05, 0.95, -0.307], [0.861, -0.197, -0.469]],
        [[11.812, 55.983, 3.529], [0.798, 0.595, 0.098], [0.548, -0.646, -0.531]],
    ],
    "BeingLiftedLittleJohn": [
        [[-24.137, 11.345, -8.186], [0.106, 0.701, 0.706], [0.723, 0.433, -0.539]],
        [[-17.208, 41.996, -5.502], [-0.46, 0.405, -0.79], [-0.445, -0.875, -0.189]],
        [[-14.608, 52.921, 8.829], [-0.417, 0.909, -0.012], [-0.814, -0.379, -0.44]],
        [[-8.781, 58.769, 12.62], [-0.161, 0.853, 0.496], [-0.746, 0.224, -0.627]],
        [[-6.274, 63.683, 10.712], [-0.213, 0.948, 0.234], [-0.25, 0.179, -0.952]],
    ],
}
ATTACKS = {
    "StrikingRoundLeftSword",
    "StrikingSemiroundLeftSword",
    "Hitting",
    "StrikingStraightStrongSword",
}


def strike(bank, c, model, tr, orig, *, trial):
    n = len(c.extras["frames"])
    px = prop_scale(model, bank)
    for key in tr:
        tr[key][:n] = trial[c.name][key][:n]
    for key in tr:
        if key[1] != "rotation" or key[0] != "RightForeArm":
            continue
        for i in range(n - 1):
            q = R.from_quat(tr[key][i : i + 2])
            delta = (q[0].inv() * q[1]).as_rotvec()
            if np.linalg.norm(delta) > np.deg2rad(119):
                excursion = delta * (1 - np.deg2rad(119) / np.linalg.norm(delta))
                tr[key][i] = (q[0] * R.from_rotvec(0.5 * excursion)).as_quat()
                tr[key][i + 1] = (q[1] * R.from_rotvec(-0.5 * excursion)).as_quat()
    if c.name in ("Hitting", "StrikingStraightStrongSword"):
        for side in ("Left", "Right"):
            toe = side + "ToeBase"
            pos = np.array(
                [world(model, tr, k)[model.names[toe], :3, 3] * px for k in range(n)]
            )
            for k in range(n - 1):
                if (
                    np.linalg.norm(pos[k] - pos[k + 1]) > 9
                    and max(pos[k, 1], pos[k + 1, 1]) < 6
                ):
                    delta = (pos[k + 1] - pos[k]) * 0.16
                    place_boot(model, tr, k, side, pos[k] + delta, px)
                    place_boot(model, tr, k + 1, side, pos[k + 1] - delta, px)
    name = c.name.replace("Semiround", "Round")
    rows = TARGETS[name]
    if n != len(rows):
        raise ValueError(name)
    for k, row in enumerate(rows):
        p, z, y = np.array(row)
        if "Round" in name:
            if k in (1, 7):
                key = ("RightForeArm", "rotation")
                q = R.from_quat(tr[key][k - 1 : k + 1])
                tr[key][k] = (
                    q[1] * R.from_rotvec(0.18 * (q[1].inv() * q[0]).as_rotvec())
                ).as_quat()
            y *= [-1, 1, -1, -1, -1, -1, 1, 1, -1, 1][k]
        else:
            old = R.from_quat(tr["Bow", "rotation"][k]).as_matrix()
            if y @ old[:, 1] < 0:
                y = -y
            if name.startswith("StrikingStraight") and k in (4, 5):
                p, z, y = tr["Bow", "translation"][k] * px, old[:, 2], old[:, 1]
        if name == "Hitting" and k not in (0, 2, 6):
            p, z, y = tr["Bow", "translation"][k] * px, old[:, 2], old[:, 1]
        rot = R.from_matrix(np.column_stack([np.cross(y, z), y, z]))
        mat = rot.as_matrix()
        if name == "Hitting":
            palms = np.array([palm(model, tr, k, "Right") * px, p])
            desired = np.zeros((1, 3))
        else:
            center_shift = [0, 0, 0, 0, 0, 8, 6, 5, -2, 0][k] if "Round" in name else 0
            desired = rot.apply(
                [offset(center_shift - 4.9), offset(center_shift + 4.9)]
            )
            palms = p + desired
        grip(model, tr, k, px, palms=palms, weapon="Bow", wrist_extension=0.05)
        for rep in range(4):
            actual = np.array(
                [palm(model, tr, k, side) * px for side in ("Right", "Left")]
            )
            if name != "Hitting":
                palms += np.mean(actual - palms, axis=0)
                grip(model, tr, k, px, palms=palms, weapon="Bow", wrist_extension=0.05)
        actual = np.array([palm(model, tr, k, side) * px for side in ("Right", "Left")])
        center = np.mean(actual[-len(desired) :] - desired, axis=0)
        tr["Bow", "translation"][k] = center / px
        tr["Bow", "rotation"][k] = rot.as_quat()
        rest = center / px - 0.129 * 1.78 * mat[:, 2]
        for node, sign in (("Upper string", 1), ("Lower string", -1)):
            tip = rest + sign * 0.356 * 1.78 * mat[:, 1]
            _put(tr, node, k, tip, _axes(rest - tip, mat[:, 0]), [1.75, 0.356, 1.75])
    if "Round" in name:
        # Swivel about the palm and compensate upper arm twist at the elbow.
        # Both operations preserve the solved hand contact.
        for side in ("Right", "Left"):
            relax(model, tr, n, side)


def relax(model, tr, n, side, *, limit=132, weight=12):
    arm = (side + "Arm", "rotation")
    fore = (side + "ForeArm", "rotation")
    q = R.from_quat(tr[arm][:n])
    r = R.from_quat(tr[fore][:n])
    axes = []
    for i in range(n):
        w = world(model, tr, i)
        h = w[model.names[arm[0]]]
        f = w[model.names[fore[0]]]
        v = h[:3, :3].T @ (palm(model, tr, i, side) - h[:3, 3])
        u = h[:3, :3].T @ (f[:3, 3] - h[:3, 3])
        axes.append([v / np.linalg.norm(v), u / np.linalg.norm(u)])
    v, u = np.array(axes).transpose(1, 0, 2)

    def pose(d):
        swivel = R.from_rotvec(v * d[:n, None])
        twist = R.from_rotvec(u * d[n:, None])
        return q * swivel * twist, twist.inv() * r

    def penalty(d):
        angles = np.stack([(a[:-1].inv() * a[1:]).magnitude() for a in pose(d)])
        return np.r_[d, np.maximum(angles - np.deg2rad(limit), 0).ravel() * weight]

    opt = least_squares(penalty, np.zeros(2 * n))
    if not opt.success:
        raise ValueError(opt.message)
    tr[arm][:n], tr[fore][:n] = [a.as_quat() for a in pose(opt.x)]


def carry(bank, c, model, tr, orig):
    john = c.name in PHASES
    name = "BeingLiftedLittleJohn" if john else "BeingLiftedPeasantC"
    keys = (PHASES if john else KEYS)[c.name]
    n = 5 if john else 3
    rows = TARGETS[name]
    if n != len(rows):
        raise ValueError(name)
    px = prop_scale(model, bank)
    for k, i in enumerate(keys):
        p, z, y = np.array(rows[i])
        old = R.from_quat(tr["Bow", "rotation"][k]).as_matrix()
        if old[:, 1] @ y < 0:
            y = -y
        rot = R.from_matrix(np.column_stack([np.cross(y, z), y, z]))
        mat = rot.as_matrix()
        _put(tr, "Bow", k, p / px, rot.as_quat(), [1, 1, 1])
        rest = p / px - 0.129 * 1.78 * mat[:, 2]
        for node, sign in (("Upper string", 1), ("Lower string", -1)):
            tip = rest + sign * 0.356 * 1.78 * mat[:, 1]
            _put(tr, node, k, tip, _axes(rest - tip, mat[:, 0]), [1.75, 0.356, 1.75])


def quiver(bank, c, a, tr, orig):
    n = len(c.extras["frames"])
    w = world_matrices(a, tr)
    px = prop_scale(a, bank)
    # Slim the case and bring it closer to the shoulder. Keep the arrow ends
    # at reach height as the case gets shorter.
    for k in range(n):
        if not tr["Quiver", "scale"][k].any():
            continue
        axis = w[k, a.names["Spine02"], :3, 2]
        tr["Quiver", "translation"][k] += axis / np.linalg.norm(axis) * 1.1 / px
        tr["Quiver", "translation"][k] += w[k, a.names["Quiver"], :3, 1] * 0.0504
        tr["Quiver", "scale"][k] *= [0.62, 0.9, 0.62]
        if (c.name == "TransitionLoadingBow" and k == 1) or (
            c.name == "TransitionUnloadBow" and k == 3
        ):
            old = w[k, a.names["Quiver"], :3, :3]
            tip = palm(a, tr, k, "Right")
            diff = tip - tr["Quiver", "translation"][k]
            rot = align(old[:, 1], diff) @ old
            tr["Quiver", "rotation"][k] = R.from_matrix(rot).as_quat()
            tr["Quiver", "translation"][k] = tip - rot[:, 1] * 0.504 * 0.9


def run(src, dst, donor):
    if (
        src.stem != "Archer00"
        or donor.stem != src.stem
        or dst.resolve() in (src.resolve(), donor.resolve())
    ):
        raise ValueError("Expected two Archer00 inputs and a fresh destination")
    actor, _ = subset(donor, tuple(ATTACKS))
    trial = {c.name: tracks_for(actor, c) for c in actor.a.animations}

    def apply(bank, c, model, tr, orig):
        if c.name in ATTACKS:
            strike(bank, c, model, tr, orig, trial=trial)
        elif c.name in PHASES or c.name in KEYS:
            carry(bank, c, model, tr, orig)

        if ("Quiver", "scale") in tr:
            quiver(bank, c, model, tr, orig)

    refit(src, dst, hook=apply)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    p.add_argument("donor", type=Path)
    args = p.parse_args()
    run(args.src, args.dst, args.donor)
