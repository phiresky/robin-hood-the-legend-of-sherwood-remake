"""Refine mounted melee arcs by measuring helmets and flail heads in 16 views."""

import numpy as np
from scipy.ndimage import maximum_filter, uniform_filter
from scipy.spatial.transform import Rotation

from armfit import align, unit
from fidelity import embedded_frames, load
from repair_mounted import ASSETS, P, _catalog, _dimensions, _hand, _put, blade


def _maps(bank, action, k):
    idx = _catalog()[bank]["actions"][action]["id"]
    arr = np.zeros((16, 256, 256, 2), "f")
    for d, fr in enumerate(embedded_frames(ASSETS, bank, idx)):
        x, y, _ = fr[k]
        rgba, m = load((ASSETS, bank, idx, d, k, x, y))
        rgb = rgba[:, :, :3].astype("f")
        valid = (
            (rgb[:, :, 1] > 0.33 * rgb[:, :, 0])
            & (rgb[:, :, 2] > 0.14 * rgb[:, :, 0])
            & m
        )
        silver = (
            valid * (0.55 + 0.45 * ((rgb.mean(2) > 55) & (np.ptp(rgb, axis=2) < 53)))
        ).astype("f")
        cov = uniform_filter(m.astype("f"), 11, mode="constant")
        score = uniform_filter(silver, 5, mode="constant") * np.clip(
            1 - cov * 1.6, 0, 1
        )
        h, w = m.shape
        xx, yy = int(x) + 128, int(y) + 128
        if min(xx, yy) < 0 or xx + w > 256 or yy + h > 256:
            raise ValueError((bank, action, k, d))
        arr[d, yy : yy + h, xx : xx + w] = np.stack([score, silver], -1)
    return arr


def _ball(vec):
    score = vec[:, :, :, 0]
    best = 0
    for h in (3, 1):
        if h == 3:
            pts = np.indices((45, 36, 45)).reshape(3, -1).T * 3.0 - [66, -20, 66]
            pts = pts[(np.linalg.norm(pts[:, [0, 2]], axis=1) > 15) & (pts[:, 1] > 22)]
            src = maximum_filter(score, size=(1, 3, 3))
        else:
            pts = np.indices((7, 7, 7)).reshape(3, -1).T * 0.65 - 1.95 + best
            src = score
        ij = np.floor(pts @ P.transpose(0, 2, 1) + 128).astype(int).clip(0, 255)
        support = src[np.arange(16)[:, None], ij[:, :, 1], ij[:, :, 0]].sum(0)
        best = pts[np.argmax(support)]
    return best, support.max()


def _helmet(vec, hips):
    w = vec[:, :, :, 1]
    v = np.indices((17, 11, 17)).reshape(3, -1).T * 2.0 - [16, -6, 16]
    v = v[(np.linalg.norm(v, axis=1) > 15) & (np.linalg.norm(v, axis=1) < 24)]
    pts = v + hips
    ij = np.floor(pts @ P.transpose(0, 2, 1) + 128).astype(int).clip(0, 255)
    support = uniform_filter(w, size=(1, 5, 5))[
        np.arange(16)[:, None], ij[:, :, 1], ij[:, :, 0]
    ].sum(0)
    support += 0.06 * v[:, 1]
    return pts[support.argmax()], support.max()


def _pose(actor, tracks, k):
    return actor.transforms({key: v[k] for key, v in tracks.items()})


def _lean(actor, tracks, k, px, vec):
    m = _pose(actor, tracks, k)
    hips = m[actor.names["Hips"]]
    base = m[actor.names["Spine02"]]
    head = m[actor.names["Head"]]
    target, confidence = _helmet(vec, hips[:3, 3] * px)
    if confidence < 13:
        return m
    origin = base[:3, 3]
    # Helmet center is above the neck pivot.
    current = head[:3, 3] + head[:3, 1] * 0.06
    correction = Rotation.from_matrix(
        align(current - origin, target / px - origin)
    ).as_rotvec()
    correction *= min(0.85, 0.76 / max(0.01, np.linalg.norm(correction)))
    chest = Rotation.from_rotvec(correction).as_matrix() @ base[:3, :3]
    tracks["Spine02", "rotation"][k] = Rotation.from_matrix(
        hips[:3, :3].T @ chest
    ).as_quat()
    changed = _pose(actor, tracks, k)
    # Keep the ends of the reins against the moving glove.
    glove = actor.names["LeftHand"]
    delta = m[actor.names["Barrel"], :3, :3].T @ (
        changed[glove, :3, 3] - m[glove, :3, 3]
    )
    for side in (-1, 1):
        for j in range(1, 6):
            tracks[f"Rein{side}_{j}", "translation"][k] += j / 5 * delta
    return changed


def _target(vec, action, k, n):
    # Idle and menacing share a hanging chain. Interpolate through occluded
    # frames from measured endpoints, in sprite pixels relative to the anchor.
    if "Menacing" in action:
        t = 1 if n == 1 else k / (n - 1)
        if action.startswith("TransitionMenacing"):
            t = 1 - t
        return np.array([-5 + t, 45 - 13 * t, 25 + t])
    if action in ("TransitionRaisingSword", "TransitionLoweringSword"):
        i = n - 1 - k if action == "TransitionLoweringSword" else k
        # The first three frames turn the wrist up, then the horse rears.
        return np.array(
            [
                [-10, 46, 16],
                [-8, 47, 19],
                [-5, 54, 23],
                [-20, 51, 12],
                [-16, 57, 14],
                [-12, 64, 11],
                [-9, 59, 17],
                [-7, 45, 24],
                [-5, 45, 25],
            ]
        )[i]
    if (
        action.startswith(("WaitingSword", "Provoking"))
        or k == 0
        and action.startswith(("Striking", "Executing"))
    ):
        return np.array([-5, 45, 25])
    if action.startswith(("Walking", "Strafing")):
        return np.array([-17, 48, 24])
    ball, score = _ball(vec)
    if score > 2.25:
        return ball
    if ball[1] < 56 and score > 1.55:
        return ball
    return None


def _swing(actor, tracks, k, M, tip):
    arm = M[actor.names["RightArm"]]
    grip = M[actor.names["Handle"], :3, 3]
    hand = M[actor.names["RightHand"], :3, :3]
    shoulder = M[actor.names["RightShoulder"], :3, :3]
    shaft = np.linalg.norm(tracks["Chain", "translation"][k])
    chain = 0.22
    # Direct the glove below the shoulder when the chain is slack.
    start = arm[:3, 3]
    dist = np.linalg.norm(tip - start)
    if dist > shaft + chain + np.linalg.norm(grip - start) * 0.91:
        goal = tip
    else:
        pivot = tip + [0, chain, 0]
        goal = pivot + shaft * unit(grip - pivot)
    turn = align(grip - start, goal - start)
    tracks["RightArm", "rotation"][k] = Rotation.from_matrix(
        shoulder.T @ turn @ arm[:3, :3]
    ).as_quat()
    grip = start + turn @ (grip - start)
    hand = turn @ hand
    axis = unit(tip - grip)
    reach = np.clip(np.linalg.norm(tip - grip), shaft - chain + 0.001, shaft + chain)
    forward = (reach**2 + shaft**2 - chain**2) / (2 * reach)
    pole = (
        np.array([0.0, 1.0, 0.0]) if abs(axis[1]) < 0.98 else np.array([-1.0, 0.0, 0.0])
    )
    link = axis * forward + unit(pole - axis * (axis @ pole)) * np.sqrt(
        max(0.0, shaft**2 - forward**2)
    )
    handle = align([0, 0, 1], link)
    tracks["Handle", "rotation"][k] = Rotation.from_matrix(hand.T @ handle).as_quat()
    tracks["Chain", "rotation"][k] = Rotation.from_matrix(
        handle.T @ align([0, 0, 1], axis * reach - link)
    ).as_quat()


def _lunge(bank, action, actor, tracks):
    # A straight or downward thrust is visibly led by the torso. Solve
    # forward lean before reaching with the arm, so neither the arm nor
    # the blade has to stretch to reach the measured point of contact.
    Hbind, H, px = _dimensions(actor, bank)
    n = len(tracks["Sword", "rotation"]) - 1
    for k in range(n):
        row = blade(bank, action, k)
        if row is None or row[6] < 7.5 or not 11 < row[7] < 24:
            continue
        axis = unit(row[3:6] - row[:3])
        target = (row[:3] - axis * 4) / px
        if target[2] * px < 20:
            continue
        m = _pose(actor, tracks, k)
        start = m[actor.names["RightArm"], :3, 3]
        gap = (np.linalg.norm(target - start) - 0.32 * H) * px
        if gap < 2:
            continue
        amount = min(1.0, gap / 16)
        hips = m[actor.names["Hips"], :3, :3]
        correction = Rotation.from_euler(
            "xy",
            [
                amount * np.clip(1.37 - 0.022 * target[1] * px, 0.35, 1.08),
                0.39 * amount,
            ],
        ).as_matrix()
        tracks["Spine02", "rotation"][k] = Rotation.from_matrix(
            np.linalg.solve(hips, correction @ m[actor.names["Spine02"], :3, :3])
        ).as_quat()
        m = _pose(actor, tracks, k)
        grip = _hand(actor, Hbind, m, H, tracks, k, "Right", target)
        if bank != "Longchamp" and amount > 0.45:
            left = m[actor.names["LeftArm"], :3, 3]
            _hand(
                actor,
                Hbind,
                m,
                H,
                tracks,
                k,
                "Left",
                left + H * np.array([0.15, 0.095, -0.21]),
            )
        aim = unit(0.56 * axis + 0.44 * unit(row[3:6] / px - grip))
        _put(tracks, k, "Sword", grip, align([0.0, 1.0, 0.0], aim))


def _kick(actor, tracks):
    # Scatlock kicks with the left boot while keeping his axe in guard.
    # Aim the thigh and shin independently so the leg can fold on recovery.
    for k, (thigh, shin) in enumerate(
        ((0.8, -1.0), (1.63, 0.88), (1.63, 0.88), (0.85, 0.18)), 1
    ):
        for parent, joint, end, angle in (
            ("Hips", "LeftUpLeg", "LeftLeg", thigh),
            ("LeftUpLeg", "LeftLeg", "LeftFoot", shin),
        ):
            M = _pose(actor, tracks, k)
            root = M[actor.names[parent], :3, :3]
            bone = M[actor.names[joint]]
            turn = align(
                M[actor.names[end], :3, 3] - bone[:3, 3],
                [0.08, -np.cos(angle), np.sin(angle)],
            )
            tracks[joint, "rotation"][k] = Rotation.from_matrix(
                np.linalg.solve(root, turn @ bone[:3, :3])
            ).as_quat()


def _axe_slam(bank, action, actor, tracks):
    bind, H, px = _dimensions(actor, bank)
    n = len(tracks["Axe", "rotation"]) - 1
    for k in range(n):
        if action == "StrikingDownSword":
            if k not in (5, 6):
                continue
        elif action.startswith("Transition") and k != (
            n - 1 if action.endswith("Menacing") else 0
        ):
            continue
        M = _pose(actor, tracks, k)
        hips = M[actor.names["Hips"], :3, :3]
        twist = Rotation.from_euler("x", 0.84).as_matrix()
        tracks["Spine02", "rotation"][k] = Rotation.from_matrix(
            np.linalg.solve(hips, twist @ M[actor.names["Spine02"], :3, :3])
        ).as_quat()
        M = _pose(actor, tracks, k)
        tip = np.array([0, 13, 51]) / px
        axis = unit(np.array([0, -0.36, 1.0]))
        right = _hand(actor, bind, M, H, tracks, k, "Right", tip - 0.34 * H * axis)
        left = _hand(actor, bind, M, H, tracks, k, "Left", tip - 0.49 * H * axis)
        shaft = unit(tip - (right + left) * 0.5)
        edge = unit(np.cross([0, 1, 0], shaft))
        _put(
            tracks,
            k,
            "Axe",
            (right + left) * 0.5 + 0.08 * H * shaft,
            np.stack([edge, shaft, np.cross(edge, shaft)], 1),
        )


def repair(bank, action, actor, tracks):
    if bank == "Scatlock":
        if action == "StrikingStraightSword":
            _kick(actor, tracks)
        elif action == "StrikingDownSword" or "Menacing" in action:
            _axe_slam(bank, action, actor, tracks)
        return
    if (
        bank in ("Sherif", "sherif", "Guisbourne", "Longchamp")
        and ("Sword", "rotation") in tracks
        and (action.startswith(("Striking", "Executing")) or "Menacing" in action)
    ):
        _lunge(bank, action, actor, tracks)
        return
    if (
        not bank.startswith("Knight")
        or action.startswith("Parrying")
        and "Smalltalk" in action
    ):
        return
    if not (
        action.startswith(("Striking", "Executing", "Parrying", "Provoking"))
        or action
        in (
            "TransitionRaisingSword",
            "TransitionLoweringSword",
            "WaitingSword",
            "WalkingSword",
            "WalkingBackwardsSword",
            "StrafingLeftSword",
            "StrafingRightSword",
        )
        or "Menacing" in action
    ):
        return
    _, _, px = _dimensions(actor, bank)
    n = len(tracks["Handle", "rotation"]) - 1
    for k in range(n):
        vec = _maps(bank, action, k)
        target = _target(vec, action, k, n)
        if target is None:
            continue
        M = _lean(actor, tracks, k, px, vec)
        _swing(actor, tracks, k, M, target / px)
