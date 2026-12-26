"""Triangulated airborne key for Robin's long staff jump."""

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

from repair_civilians import JOINTS, _prepare
from repair_heroes import _orient, _reach


def select(bank, actions):
    return (
        actions.intersection({"JumpingLongSword"}) if bank == "RobinHood" else set(),
        _jump,
        (),
    )


def _jump(bank, clip, actor, tracks, original):
    # The long jump holds a single airborne pose. Opposed side views give
    # height and depth, with the other two cardinal views fixing the spread.
    targets = {
        "Hips": (0, 33, 0),
        "Head": (0, 49, 7),
        "RightHand": (-10, 37, -14),
        "RightForeArm": (-8, 43, -6),
        "LeftHand": (2, 47, 24),
        "LeftForeArm": (6, 45, 17),
        "RightLeg": (-5, 27, 12),
        "RightFoot": (-6, 13, 20),
        "RightToeBase": (-6, 15, 26),
        "LeftLeg": (7, 17, -6),
        "LeftFoot": (6, 20, -16),
        "LeftToeBase": (6, 16, -21),
    }
    _, parents, zoom, *_ = _prepare(actor, bank)
    basis = actor.transforms()[parents[0], :3, :3]
    pose = {k: v[0].copy() for k, v in original.items()}
    keys = [
        (name, "rotation")
        for name in (*JOINTS, "LeftLeg", "RightLeg", "LeftFoot", "RightFoot")
    ]
    start = Rotation.from_quat([pose[k] for k in keys])
    root = "Hips", "translation"
    ids = [actor.names[k] for k in targets]
    goal = np.array(list(targets.values()))

    def residual(x):
        pose[root] = original[root][0] + np.linalg.solve(basis, x[:3] / zoom)
        q = (Rotation.from_rotvec(x[3:].reshape(-1, 3)) * start).as_quat()
        pose.update(zip(keys, q, strict=True))
        joints = actor.transforms(pose)[ids, :3, 3] * zoom
        return np.r_[(joints - goal).ravel(), x[3:] * 2.5]

    fit = least_squares(
        residual, np.zeros(3 + 3 * len(keys)), diff_step=0.001, max_nfev=18
    )
    residual(fit.x)
    for k in [root, *keys]:
        tracks[k][0] = pose[k]
    grip = _reach(
        actor,
        tracks,
        0,
        "Right",
        np.array([-10, 36, -15]),
        zoom,
        actor.transforms(pose),
        bank,
    )
    tracks["Staff", "translation"][0] = grip / zoom
    _orient(tracks, 0, "Staff", np.array([16.0, 20.0, -23.0]))
