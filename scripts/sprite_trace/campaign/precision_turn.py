"""Remove abrupt axial twists while keeping the grip fixed."""

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

# Motions with a measured step over 150 degrees. Exclude the crenel exit,
# which changes the actor's heading by eight facings at the wall anchor.
TARGETS = {
    "Archer": {
        "LeaningOut",
        "StrikingLeftSmalltalk",
        "StrikingRoundLeftSword",
        "StrikingSemiroundLeftSword",
    },
    "Friar Tuck": {"ExecutingSword", "StrikingLeftSword"},
    "Guard A": {
        "BeingDroppedPeasantC",
        "BeingLiftedPeasantC",
        "ExtractingArrowSword",
        "Hitting",
        "StrikingRoundLeftSword",
        "StrikingSemiroundLeftSword",
    },
    "Guard B": {"StrikingRoundRightSword", "StrikingSemiroundRightSword"},
    "Guisbourne": {
        "ExecutingSword",
        "StrikingRoundLeftSword",
        "StrikingSemiroundLeftSword",
        "TransitionCharging",
    },
    "Knight": {
        "StrikingLeftSmalltalk",
        "StrikingLowLeftSmalltalk",
        "StrikingRoundLeftSword",
        "StrikingRoundRightSword",
        "StrikingSemiroundLeftSword",
        "StrikingSemiroundRightSword",
    },
    "LadyMarian": {
        "ExecutingSword",
        "StrikingRoundLeftSword",
        "StrikingSemiroundLeftSword",
    },
    "LittleJohn": {"ExecutingSword"},
    "Longchamp": {"FallingBackSword"},
    "MerryManA": {"StrikingRoundLeftSword", "StrikingSemiroundLeftSword"},
    "MerryManB": {
        "StrikingRoundRightSword",
        "StrikingSemiroundRightSword",
        "ThrowingApple",
        "TransitionParryingSwordWaitingSword",
    },
    "MerryManBow": {"StrikingRoundRightSword"},
    "MerryManC": {"ExecutingSword"},
    "MerryManStaff": {
        "ExecutingSword",
        "StrikingRoundLeftSword",
        "StrikingRoundRightSword",
        "StrikingSemiroundLeftSword",
        "StrikingSemiroundRightSword",
    },
    "Officier B": {
        "StrikingLeftSword",
        "StrikingRoundLeftSword",
        "StrikingRoundRightSword",
        "StrikingSemiroundLeftSword",
        "StrikingSemiroundRightSword",
        "TransitionLoweringSword",
        "TransitionRaisingSword",
    },
    "RobinHood": {
        "StrikingLeftSmalltalk",
        "StrikingLeftSword",
        "StrikingRightSword",
        "StrikingRoundLeftSword",
        "StrikingRoundRightSword",
        "StrikingSemiroundLeftSword",
        "StrikingSemiroundRightSword",
    },
    "Scatlock": {
        "DrinkingAle",
        "ExecutingSword",
        "StrikingRoundLeftSword",
        "StrikingRoundRightSword",
        "StrikingSemiroundLeftSword",
        "StrikingSemiroundRightSword",
        "TakingNet",
    },
    "Sherif": {
        "ExecutingSword",
        "StrikingRoundLeftSword",
        "StrikingSemiroundLeftSword",
    },
    "Soldier A": {"StrikingRoundLeftSword", "StrikingSemiroundLeftSword"},
    "Soldier B": {
        "StrikingLowLeftSmalltalk",
        "StrikingRightSword",
        "TransitionClimbingLadderUpWaitingCrouched",
        "TransitionClimbingLadderUpWaitingUprightAlerted",
        "TransitionWaitingCrouchedClimbingLadderDown",
        "TransitionWaitingSwordParryingSword",
    },
    "Stuteley": {
        "ExecutingSword",
        "StrikingRoundLeftSword",
        "StrikingSemiroundLeftSword",
    },
    "Trainer": {
        "ExecutingSword",
        "StrikingRoundLeftSword",
        "StrikingSemiroundLeftSword",
    },
    "sherif": {
        "ExecutingSword",
        "StrikingRoundLeftSword",
        "StrikingSemiroundLeftSword",
    },
}


def select(bank, actions):
    return actions & TARGETS.get(bank.rstrip("012345"), set()), repair, ()


def _angles(q):
    dots = np.abs(np.sum(q[1:] * q[:-1], axis=2))
    return np.degrees(2 * np.arccos(np.clip(dots, 0, 1)))


def _balance(actor, tracks, n, names, weapon=False):
    q = np.stack([tracks[name, "rotation"][:n] for name in names], axis=1).astype(float)
    q /= np.linalg.norm(q, axis=2, keepdims=True)
    angles = _angles(q)
    if angles.max() < 149:
        return
    if weapon:
        axes = np.array([[0, 0, 1], [0, 0, 1]], float)
    else:
        axes = np.array(
            [actor.nodes[actor.names[j]].translation for j in names[1:]], float
        )
        offsets = axes.copy()
        axes /= np.linalg.norm(axes, axis=1, keepdims=True)
    # Twisting about the direction of the next bone leaves its pivot
    # invariant. Cancel that rotation at the next joint so even the
    # orientation of the hand or foot is preserved. The flail head is
    # rotationally symmetric around its local +Z chain.
    basis = (
        Rotation.from_quat(q.reshape(-1, 4)).as_matrix().reshape(n, len(names), 3, 3)
    )
    idx = np.unique(np.where(angles >= 142)[0][:, None] + [0, 1])
    if not weapon:
        upper = basis[idx, 0]
        fore = upper @ basis[idx, 1]
        reach = upper @ offsets[0] + fore @ offsets[1]
        reach /= np.linalg.norm(reach, axis=1, keepdims=True)
    parent = None
    if weapon:
        parent = "RightHand"
        axis = tracks["Handle", "translation"][idx].astype(float)
    elif names[0].endswith("Arm"):
        parent = names[0][:-3] + "Shoulder"
        axis = np.array(actor.nodes[actor.names[names[0]]].translation, float)[None, :]
    if parent:
        axis = axis / np.linalg.norm(axis, axis=1, keepdims=True)
        old = tracks[parent, "rotation"][:n]
        base = Rotation.from_quat(old[idx])
        q = np.concatenate([q, old[:, None]], axis=1)

    def result(x):
        twist = (
            Rotation.from_rotvec(
                (x[: 2 * len(idx)].reshape(-1, 2, 1) * axes).reshape(-1, 3),
                degrees=True,
            )
            .as_matrix()
            .reshape(-1, 2, 3, 3)
        )
        m = basis[idx].copy()
        if not weapon:
            swing = Rotation.from_rotvec(
                x[2 * len(idx) : 3 * len(idx), None] * reach, degrees=True
            ).as_matrix()
            m[:, 0] = swing @ upper
            m[:, 2] = (swing @ fore).swapaxes(1, 2) @ fore @ m[:, 2]
        m[:, :2] = m[:, :2] @ twist
        m[:, 1:] = twist[:, : m.shape[1] - 1].swapaxes(-1, -2) @ m[:, 1:]
        out = q.copy()
        if parent:
            roll = Rotation.from_rotvec(x[-len(idx) :, None] * axis, degrees=True)
            out[idx, -1] = (base * roll).as_quat()
            m[:, 0] = roll.inv().as_matrix() @ m[:, 0]
        out[idx, : len(names)] = (
            Rotation.from_matrix(m.reshape(-1, 3, 3))
            .as_quat()
            .reshape(len(idx), len(names), 4)
        )
        return out

    def cost(x):
        step = _angles(result(x))
        return np.r_[
            x,
            1.8 * x[2 * len(idx) :],
            (10 * np.maximum(step - 132, 0) + 22 * np.maximum(step - 146, 0)).ravel(),
        ]

    fit = least_squares(
        cost,
        np.zeros(((2 if weapon else 3) + int(parent is not None)) * len(idx)),
        max_nfev=18,
        diff_step=1e-5,
        bounds=(-80, 80),
    )
    corrected = result(fit.x)
    if _angles(corrected).max() < angles.max():
        for j, name in enumerate(names + ([parent] if parent else [])):
            tracks[name, "rotation"][idx] = corrected[idx, j]


def repair(bank, clip, actor, tracks, original):
    n = len(clip.extras["frames"])
    if bank.startswith("Knight") and "round" in clip.name.lower():
        # The flail descends in front of the horse and stays low across
        # the impact. A single occluded frame placed it behind the rider.
        dst, src = (9, 10) if "Right" in clip.name else (4, 3)
        for joint in (
            "RightShoulder",
            "RightArm",
            "RightForeArm",
            "RightHand",
            "Handle",
            "Chain",
        ):
            rotation = tracks[joint, "rotation"]
            rotation[dst] = rotation[src]
    for side in ("Left", "Right"):
        _balance(actor, tracks, n, [side + j for j in ("Arm", "ForeArm", "Hand")])
        _flex(actor, tracks, n, [side + j for j in ("Arm", "ForeArm", "Hand")])
    if bank == "LittleJohn":
        for side in ("Right", "Left"):
            _balance(actor, tracks, n, [side + j for j in ("UpLeg", "Leg", "Foot")])
    if bank.startswith("Knight"):
        _balance(actor, tracks, n, ["Handle", "Chain"], True)


def _flex(actor, tracks, n, names):
    # A fully extended arm can fold in one impact key. Axial twist alone
    # cannot ease this change. Allow a small clavicle adjustment while
    # keeping the hand in world space.
    chain = [names[0][:-3] + "Shoulder", *names]
    q = np.stack([tracks[name, "rotation"][:n] for name in chain], axis=1).astype(float)
    angles = _angles(q)
    if angles.max() <= 149:
        return
    idx = np.unique(np.where(angles >= 149)[0][:, None] + [0, 1])
    offsets = np.array([actor.nodes[actor.names[j]].translation for j in names], float)
    basis = Rotation.from_quat(q[idx].reshape(-1, 4)).as_matrix().reshape(-1, 4, 3, 3)

    def forward(m):
        a, b, c = m[:, 0], m[:, 1], m[:, 2]
        return a @ offsets[0] + (a @ b) @ offsets[1] + (a @ b @ c) @ offsets[
            2
        ], a @ b @ c

    target, fore = forward(basis)

    def trial(x):
        m = basis.copy()
        m[:, :3] = m[:, :3] @ Rotation.from_rotvec(
            x.reshape(-1, 3), degrees=True
        ).as_matrix().reshape(-1, 3, 3, 3)
        wrist, after = forward(m)
        m[:, 3] = after.swapaxes(1, 2) @ fore @ m[:, 3]
        out = q.copy()
        out[idx] = Rotation.from_matrix(m.reshape(-1, 3, 3)).as_quat().reshape(-1, 4, 4)
        return out, wrist - target

    def cost(x):
        out, err = trial(x)
        return np.r_[
            x, 8000 * err.ravel(), 6 * np.maximum(_angles(out) - 143, 0).ravel()
        ]

    fit = least_squares(
        cost, np.zeros(9 * len(idx)), diff_step=1e-5, bounds=(-12, 12), max_nfev=12
    )
    out, err = trial(fit.x)
    if (
        _angles(out).max() < angles.max()
        and np.max(np.linalg.norm(err, axis=1)) < 0.003
    ):
        for j, name in enumerate(chain):
            tracks[name, "rotation"][idx] = out[idx, j]
