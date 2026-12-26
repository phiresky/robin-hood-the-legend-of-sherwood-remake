"""Avoid elbow flips while the archer lifts the bow over his shoulder."""

import itertools

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import arm_pose
from repair_mounted import _dimensions
from repair_ranged import _draw_index

ACTIONS = {
    "TransitionWaitingUprightRunningUpright",
    "TransitionWalkingUprightRunningUpright",
    "TransitionRunningUprightWalkingUpright",
    "TransitionRunningUprightWaitingUpright",
    "TransitionWaitingUprightWaitingAlerted",
    "TransitionWaitingAlertedWaitingUpright",
    "TransitionWaitingAlertedWaitingUprightOfficer",
}


def select(bank, actions):
    return ACTIONS & actions if bank.startswith("Archer") else set(), repair, ()


def repair(bank, clip, actor, tracks, original):
    bind, h, px = _dimensions(actor, bank)
    n = len(clip.extras["frames"])
    # The elbow sweeps outwards and then down. Let it clear the quiver
    # instead of pointing backwards at the top of the draw.
    for i in range(n):
        k = _draw_index(clip.name, i)
        if k not in (4, 5, 6, 7):
            continue
        target = np.array([9.0, 54.0, 10.0]) / px if k == 7 else None
        m = actor.transforms({key: v[i] for key, v in tracks.items()})
        if target is None:
            wrist = m[actor.names["LeftHand"], :3, 3]
            elbow = m[actor.names["LeftForeArm"], :3, 3]
            target = wrist + 0.032 * h * (wrist - elbow) / np.linalg.norm(wrist - elbow)
        pole = np.array([1.0, -0.7, 0.04])
        for (j, key), rot in arm_pose(actor, m, bind, h, "Left", target, pole).items():
            tracks[actor.nodes[j].name, key][i] = Rotation.from_matrix(rot).as_quat()
    # Twist around the wrist axis is unconstrained by the palm target.
    # Choose the least abrupt sequence of twists without moving either joint.
    q = tracks["LeftForeArm", "rotation"][:n]
    axis = np.array(actor.nodes[actor.names["LeftHand"]].translation)
    axis = axis / np.linalg.norm(axis)
    roll = np.arange(-180, 180, 10)
    twist = Rotation.from_rotvec(np.radians(roll)[:, None] * axis)
    choices = np.array([(Rotation.from_quat(r) * twist).as_quat() for r in q])
    penalty = (roll * 0.29) ** 2
    cost = penalty.copy()
    parents = []
    for a, b in itertools.pairwise(choices):
        angle = np.degrees(2 * np.arccos(np.clip(np.abs(a @ b.T), 0, 1)))
        scores = cost[:, None] + angle**2
        parents.append(scores.argmin(axis=0))
        cost = scores.min(axis=0) + penalty
    j = cost.argmin()
    for i in reversed(range(n)):
        q[i] = choices[i, j]
        if i:
            j = parents[i - 1][j]
