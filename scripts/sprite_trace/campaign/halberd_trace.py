"""Recover Guard A's halberd path from the sixteen silhouettes at each key."""

from concurrent.futures import ProcessPoolExecutor

import numpy as np
from scipy.ndimage import distance_transform_edt, gaussian_filter
from scipy.optimize import minimize
from scipy.spatial.transform import Rotation as R

from carryfit import subset
from reconstruct_score import _reference
from repair_cast import tracks_for
from repair_mounted import _dimensions
from sequence_fit import cameras

# Sample the shaft, blade, rear lug and collar in the coordinates of halberd.py.
C = cameras().reshape(32, 3)
pts = np.array(
    [[0, y, 0] for y in range(-40, 53, 2)]
    + [
        [-x, 38 + y, 0]
        for x in [2, 3, 4, 5, 6]
        for y in range(-3, 4)
        if abs(y) < 1.5 + x * 0.5
    ]
    + [[x, 38, 0] for x in [1.5, 2.7]]
    + [[2 * np.cos(t), 22, 2 * np.sin(t)] for t in np.arange(0, 6.2, 0.8)]
)


def field(bank, action, k):
    out = []
    for d in range(16):
        _rgb, m, x, y = _reference(bank, action, d, k)
        mask = np.zeros((240, 240), bool)
        i, j = np.nonzero(m)
        mask[y + 120 + i, x + 120 + j] = 1
        dist = distance_transform_edt(~mask) - distance_transform_edt(mask)
        # Reward the narrow centerline. Deep interiors are more likely to
        # be torso pixels than a match to the blade on the far end of the shaft.
        out.append(
            gaussian_filter(
                dist.clip(-1.35, 4) + np.clip((-dist - 2) * 0.46, 0, 1.42), 0.48
            )
        )
    return np.array(out, dtype="f")


def sample_loss(maps, p):
    uv = (p @ C.T).reshape((-1, len(pts), 16, 2)) + 119.5
    uv = uv.clip(0, 238)
    i, j = uv.astype(int).transpose(3, 0, 1, 2)
    u, v = uv.transpose(3, 0, 1, 2) - [i, j]
    d = np.arange(16)
    z = (1 - u) * ((1 - v) * maps[d, j, i] + v * maps[d, j + 1, i]) + u * (
        (1 - v) * maps[d, j, i + 1] + v * maps[d, j + 1, i + 1]
    )
    return z[:, :47].mean((1, 2)) + 0.72 * z[:, 47:].mean((1, 2))


def estimate(args):
    bank, name, action, k, origin, rot, scale = args
    maps = field(bank, action, k)

    def transform(sign, angle, offset=0):
        m = (
            rot
            @ R.from_euler("x", 180 if sign else 0, degrees=True).as_matrix()
            @ R.from_euler("y", angle, degrees=True).as_matrix()
        )
        return (pts * scale) @ m.T + origin + offset * m[:, 1]

    result = []
    for sign in [False, True]:
        options = [
            (angle, offset)
            for angle in range(-180, 180, 30)
            for offset in range(-14, 15, 2)
        ]
        scores = sample_loss(maps, np.array([transform(sign, *o) for o in options]))
        best = scores.argmin()
        angle, offset = options[best]

        def refine(x, sign=sign, angle=angle, offset=offset):
            p = transform(sign, angle + x[3] * 10, offset + x[2]) - origin
            m = R.from_rotvec(rot @ np.array([x[0], 0, x[1]]) / 40).as_matrix()
            return sample_loss(maps, p @ m.T + origin + x[4:])[0] + 0.004 * np.sum(x**2)

        r = minimize(
            refine,
            np.zeros(7),
            method="L-BFGS-B",
            options={"maxiter": 20, "eps": 0.015},
        )
        result.append((r.fun, sign, angle + 10 * r.x[3], offset + r.x[2], r.x))
    _, sign, angle, t, x = result[int(result[1][0] + 0.24 < result[0][0])]
    m = (
        rot
        @ R.from_euler("x", 180 if sign else 0, degrees=True).as_matrix()
        @ R.from_euler("y", angle, degrees=True).as_matrix()
    )
    m = R.from_rotvec(rot @ np.array([x[0], 0, x[1]]) / 40).as_matrix() @ m
    return (
        name,
        k,
        np.r_[origin + x[4:] + m[:, 1] * t, R.from_matrix(m).as_quat()].tolist(),
    )


def trace(src, workers):
    a, _ = subset(src, ("",))
    px = _dimensions(a, src.stem)[2]
    jobs = []
    for c in a.a.animations:
        tr = tracks_for(a, c)
        if ("Pole", "rotation") not in tr or c.name == "WaitingHidden":
            continue
        for k in range(len(c.extras["frames"])):
            if not tr["Pole", "scale"][k].any():
                continue
            jobs.append(
                (
                    src.stem,
                    c.name,
                    c.extras["actionId"],
                    k,
                    tr["Pole", "translation"][k] * px,
                    R.from_quat(tr["Pole", "rotation"][k]).as_matrix(),
                    tr["Pole", "scale"][k],
                )
            )
    results = {}
    with ProcessPoolExecutor(workers) as pool:
        for name, k, pose in pool.map(estimate, jobs):
            results.setdefault(name, {})[k] = pose
    return results
