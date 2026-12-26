"""Reconstruct Guisbourne's low reach, gestures, sword recovery and guard."""

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import align, unit
from refine_guards import hull, refine
from repair_mounted import _dimensions, _hand, _put, blade
from revisit_nobles import _body

DRAW = {"TransitionRaisingSword", "TransitionLoweringSword"}
STOWED = {"Searching", "WakingUp", "Pointing", "Hitting"}
RISE = "StandingUpSword"
LOW = "ParryingLowSword"
THRUST = {"StrikingStraightSword", "StrikingStraightStrongSword"}
MELEE = THRUST | {
    LOW,
    "Menacing",
    "TransitionWaitingSwordMenacing",
    "TransitionMenacingWaitingSword",
    "WaitingSword",
    "StrikingDownSword",
    "StrikingRoundRightSword",
    "StrikingSemiroundRightSword",
    "ParryingLowLeftSmalltalk",
    "ParryingLowRightSmalltalk",
    "StrikingLowLeftSmalltalk",
    "ParryingRightSmalltalk",
}


def select(bank, actions):
    names = DRAW | STOWED | MELEE | {RISE, "TransitionCharging"}
    return names & actions if bank == "Guisbourne" else set(), repair, ()


def _gesture(name, k, n):
    # The five-frame search and the longer wake-up share their bend.
    # Both feet remain under the hips while the right glove reaches down.
    if name in ("Searching", "WakingUp"):
        mid = k not in (0, n - 1)
        low = k % 2 == 1
        right = (-6, 7 if low else 10, 26 if low else 23) if mid else (-6, 17, 20)
        return (
            (26 if mid else 28, 1.55 if mid else 1.06, 0.5, (5, 2), (5, -1)),
            right,
            (8, 28, -5),
            0.14 if mid else 0.42,
        )
    if name == "Pointing":
        phase = min(k, n - 1 - k)
        right = [(-6, 34, 19), (-5, 39, 26), (-4, 38, 34)][phase]
        return (29, 0.57, 1.13, (5, 2), (5, -1)), right, (6, 31, 4), 0.52
    # The punch lands on the fourth key and holds for one more.
    phase = [0, 1, 2, 3, 3, 4, 5, 6][k]
    pitch = [0.32, 0.19, -0.12, 0.73, 0.61, 0.41, 0.35][phase]
    turn = [-0.45, -0.77, -0.66, 1.03, 0.82, 0.36, 0.19][phase]
    right = [
        (-9, 33, 6),
        (-11, 37, -3),
        (-11, 37, -6),
        (3, 38, 35),
        (1, 39, 24),
        (-7, 35, 12),
        (-7, 34, 11),
    ][phase]
    left = [
        (7, 31, 7),
        (4, 33, 12),
        (1, 33, 12),
        (9, 31, 0),
        (7, 30, 1),
        (8, 31, 4),
        (8, 32, 7),
    ][phase]
    return (
        (
            27 if phase == 3 else 29,
            pitch,
            turn,
            (5, [-5, -10, -10, -13, -10, -4, -4][phase]),
            (5, 4),
        ),
        right,
        left,
        0.63,
    )


def _drawn_pose(name, k):
    # Hip height, pitch, yaw, right and left ankle landmarks.
    if name == RISE:
        return [
            (5, -1.7, 0.0, (6, 25), (6, 21)),
            (6, -0.93, 0.0, (6, 25), (6, 21)),
            (7, -0.39, 0.12, (5, 24), (5, 14)),
            (8, -0.25, 0.04, (5, 20), (5, 10)),
            (16, 0.73, -0.22, (5, 5), (5, 12)),
            (22, 0.76, 0.35, (5, 6), (5, 11)),
            (26, 0.55, 0.57, (5, 11), (5, -6)),
            (28, 0.39, 0.73, (5, 11), (5, -9)),
        ][k]
    if name == LOW:
        return [
            (28, 0.13, -0.25, (5, 11), (5, -9)),
            (27, 0.24, 0.23, (5, 11), (5, -9)),
            (23, 0.61, 0.8, (5, 11), (5, -9)),
            (27, 0.49, 0.8, (10, 11), (8, -4)),
            (35, 0.46, 0.9, (21, 11), (20, -1)),
            (35, 0.46, 0.9, (21, 11), (20, -1)),
            (30, 0.4, 0.85, (10, 11), (8, -9)),
        ][k]
    y, pitch, turn = 28, 0.39, 0.73
    if name in THRUST:
        phase = (
            [0, 1, 3, 4, 4, 3]
            if name == "StrikingStraightSword"
            else [0, 1, 2, 3, 4, 4, 3]
        )[k]
        y, pitch, turn = [
            (28, 0.39, 0.73),
            (27, 0.38, 0.35),
            (26, 0.29, 0.12),
            (26, 0.7, 0.91),
            (25, 0.9, 1.3),
        ][phase]
    elif "Menacing" in name:
        phase = 2 if name == "Menacing" else k if name.endswith("Menacing") else 2 - k
        pitch += phase * 0.39
        y -= phase
    elif name.startswith("Striking") and name.endswith("Sword"):
        phase = k - (1 if name == "StrikingDownSword" and k >= 4 else 0)
        pitch = [0.39, 0.35, 0.12, -0.18, 0.44, 1.1, 1.18, 0.35, 0.44, 0.39][phase]
        turn = [0.73, 0.27, -0.55, -0.77, 0.25, 1.0, 1.14, 0.6, 0.5, 0.73][phase]
        if phase in (5, 6):
            y = 25
        if name != "StrikingDownSword" and phase == 6:
            pitch = 0.51
    elif "Low" in name:
        phase = [0, 0.4, 0.7, 1.0, 1.0, 0.52][k]
        y -= phase * 6
        pitch += phase * 0.11
        turn += phase * 0.42
    return (y, pitch, turn, (5, 11), (5, -9))


def _blade(name, k):
    # At floor contact, specular pixels from the armor and sword overlap.
    # Use the hilt and tip seen from the opposed side and frontal views.
    if name == RISE and k < 4:
        return [
            (-10, 4, -6, 6, 11, -31),
            (-10, 5, -2, -10, 31, 1),
            (-15, 1, -11, -9, 0, 18),
            (-15, 1, -11, -9, 0, 18),
        ][k]
    if name == "StrikingLowLeftSmalltalk" and k == 1:
        return (3, 29, 18, 14, 46, 16)
    if name == "ParryingLowLeftSmalltalk" and k in (3, 4):
        return (0, 24, 10, 5, 6, 17)
    line = blade("Guisbourne", name, k)
    if line is None or line[6] < 5 or not 11 <= line[7] <= 26:
        return None
    d = unit(line[3:6] - line[:3])
    return np.r_[line[:3] - 4 * d, line[3:6]]


def repair(bank, clip, actor, tracks, original):
    name = clip.name
    bind, h, px = _dimensions(actor, bank)
    n = len(clip.extras["frames"])
    for k in range(n):
        target = hull(bank, name, k)
        if name in DRAW:
            step = k if name == "TransitionRaisingSword" else 7 - k
            if step < 7:
                if target:
                    refine(
                        actor, tracks, k, px, target, False, False, preserve_hands=True
                    )
                continue
        if name == "TransitionCharging" and k < 9:
            if target:
                refine(actor, tracks, k, px, target, False, False, preserve_hands=True)
            continue
        stowed = name in STOWED
        if stowed:
            pose, right, left, angle = _gesture(name, k, n)
        else:
            line = _blade("WaitingSword", 0) if name in DRAW else _blade(name, k)
            if line is None:
                continue
            right = line[:3]
            left = (10, 30, -4)
            pose = _drawn_pose(name, k)
            angle = 0.91
            if name == RISE:
                left = [
                    (11, 5, 0),
                    (11, 18, 6),
                    (9, 19, 10),
                    (9, 23, 11),
                    (9, 26, 15),
                    (12, 29, 14),
                    (12, 32, 5),
                    left,
                ][k]
                angle = 0.08 if k < 5 else 0.65 if k < 7 else 0.91
        m = _body(actor, tracks, k, bind, px, pose)
        if name == RISE and k < 4:
            tracks["Hips", "translation"][k, 2] -= 400 / px
            m = actor.transforms({key: v[k] for key, v in tracks.items()})
        grip = _hand(actor, bind, m, h, tracks, k, "Right", np.array(right) / px)
        _hand(actor, bind, m, h, tracks, k, "Left", np.array(left) / px)
        offset = 3 if name in ("Searching", "WakingUp") else 2
        belt = np.array([7, pose[0] + 1, offset]) / px
        outward = Rotation.from_euler("x", np.pi / 2 - angle).as_matrix()
        _put(tracks, k, "Scabbard", belt, outward)
        if stowed:
            axis = outward[:, 1]
            _put(
                tracks, k, "Sword", belt + axis * 3 / px, outward @ np.diag([-1, -1, 1])
            )
        else:
            aim = unit(np.array(line[3:6]) / px - grip)
            _put(tracks, k, "Sword", grip, align([0, 1, 0], aim))
        if target:
            refine(
                actor, tracks, k, px, target, not stowed, False, preserve_hands=stowed
            )
        if name == RISE and k <= 4:
            _seated_legs(actor, tracks, k, bind)
    if name in STOWED | MELEE | {RISE, "TransitionCharging"}:
        _damp(tracks, name)


def _seated_legs(actor, tracks, k, bind):
    # The ankle crosses the pelvis height as Guisbourne sits up.
    # A fixed forward pole flips the knee when the shin points forward.
    m = actor.transforms({key: v[k] for key, v in tracks.items()})
    for side in ("Left", "Right"):
        hip, shin, foot = [actor.names[side + x] for x in ("UpLeg", "Leg", "Foot")]
        upper = bind[shin, :3, 3] - bind[hip, :3, 3]
        lower = bind[foot, :3, 3] - bind[shin, :3, 3]
        d = m[foot, :3, 3] - m[hip, :3, 3]
        axis = unit(d)
        bend = unit(np.array([0, axis[2], -axis[1]]))
        l1, l2 = np.linalg.norm(upper), np.linalg.norm(lower)
        reach = min(np.linalg.norm(d), l1 + l2 - 0.001)
        along = (l1 * l1 - l2 * l2 + reach * reach) / (2 * reach)
        knee = axis * along + bend * np.sqrt(max(0, l1 * l1 - along * along))
        thigh = align(upper, knee) @ bind[hip, :3, :3]
        calf = align(lower, d - knee) @ bind[shin, :3, :3]
        ankle = (
            Rotation.from_euler("x", [-1.42, -1.3, -1.1, -0.68, 0][k]).as_matrix()
            @ bind[foot, :3, :3]
        )
        for j, parent, child in (
            (hip, m[actor.names["Hips"], :3, :3], thigh),
            (shin, thigh, calf),
            (foot, calf, ankle),
        ):
            tracks[actor.nodes[j].name, "rotation"][k] = Rotation.from_matrix(
                np.linalg.solve(parent, child)
            ).as_quat()


def _damp(tracks, name):
    # Ease sharp elbow turns on the free hand without shifting the grip.
    for side in ("Left", "Right") if name in STOWED else ("Left",):
        for bone in ("Arm", "ForeArm"):
            q = tracks[side + bone, "rotation"][:-1]
            r = Rotation.from_quat(q)
            delta = (r[1:] * r[:-1].inv()).as_rotvec()
            angle = np.linalg.norm(delta, axis=1)
            change = delta * np.clip((angle - 1.10) * 0.19, 0, 0.24)[:, None]
            turn = np.zeros((len(q), 3))
            turn[1:] -= change
            turn[:-1] += change
            turn[[0, -1]] = 0
            if name == "Hitting" and side == "Right":
                turn[3:5] = 0
            q[:] = (Rotation.from_rotvec(turn) * r).as_quat()
