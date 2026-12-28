"""Reduce arm rotation spikes while preserving a two-handed grip."""

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

from armfit import unit
from precision_feet import world


def adjust(rotations, arm, fore, swivel, angles):
    """Roll both limb segments and swing the elbow around the grip line."""
    q, r, s = rotations
    p, t, w = angles.reshape(3, -1, 1)
    u = Rotation.from_rotvec(p * arm)
    v = Rotation.from_rotvec(t * fore)
    return Rotation.from_rotvec(w * swivel) * q * u, u.inv() * r * v, v.inv() * s


def smooth(a, tr, clip):
    """Minimize changes between adjacent keys of a non-looping action."""
    if clip.extras["loop"]:
        raise ValueError(f"Need an open sequence for {clip.name}")
    bind = a.transforms()
    palm = 0.032 * np.ptp(a.skin(bind)[:, 1])
    ticks = np.asarray(clip.extras["frames"])[:-1, 0] + 1
    n = len(ticks) + 1
    poses = [world(a, tr, k) for k in range(n)]
    for side in ("Right", "Left"):
        keys = [(side + part, "rotation") for part in ("Arm", "ForeArm", "Hand")]
        joints = [a.names[key[0]] for key in keys]
        rotations = [Rotation.from_quat(tr[key][:n]) for key in keys]

        def axis(i):
            x, y = bind[joints[i : i + 2]]
            return unit(np.linalg.solve(x[:3, :3], y[:3, 3] - x[:3, 3]))

        arm, fore = axis(0), axis(1)
        swivel = []
        for m in poses:
            upper, lower, hand = m[joints, :3, 3]
            line = hand + unit(hand - lower) * palm - upper
            parent = m[a.names[side + "Shoulder"], :3, :3]
            swivel.append(unit(np.linalg.solve(parent, line)))
        swivel = np.asarray(swivel)

        def residual(x):
            frames = adjust(rotations, arm, fore, swivel, x)
            ang = np.array([(z[:-1].inv() * z[1:]).magnitude() for z in frames])
            speed = ang / ticks
            return np.r_[
                0.25 * x[: 2 * n], 0.42 * x[2 * n :], 0.3 * speed.ravel(),
                4 * np.maximum(ang - np.deg2rad(125), 0).ravel(),
                4 * np.maximum(speed - np.deg2rad(80), 0).ravel(),
            ]

        bounds = np.repeat([1.3, 1.3, 0.65], n)
        result = least_squares(
            residual, np.zeros(3 * n), bounds=(-bounds, bounds), max_nfev=18
        )
        for key, z in zip(keys, adjust(rotations, arm, fore, swivel, result.x), strict=True):
            tr[key][:n] = z.as_quat()
