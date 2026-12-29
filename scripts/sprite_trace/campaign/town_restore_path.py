"""Guide the carried bow around the body and return arrows to the quiver."""

import numpy as np
from guard_restore_ik import exp, skew, turn
from scipy.interpolate import PchipInterpolator
from scipy.spatial.transform import Rotation
from town_contacts import limb_offset

EQUIP = "TransitionEquipBow"
STOW = "TransitionUnequipBow"
LOAD = "TransitionLoadingBow"
UNLOAD = "TransitionUnloadBow"
SWING = "StrikingSemiroundRightSword"


def offset(name, t):
    # World-space correction in native pixels. The two transfers have
    # different timings and hand stations along the curved limb.
    if name == SWING:
        return np.maximum(0, 1 - ((t - 5.8) / 0.5) ** 2)[:, None] ** 2 * [
            0,
            -1.15,
            0.35,
        ]
    points = {
        EQUIP: [
            (1, 0, 0, 0),
            (2, 0, 0.2, -1),
            (3, 0.8, 0.2, -2.5),
            (3.5, 4, 0, -1.7),
            (4, 5.75, -0.3, 1),
            (4.5, 7, 0, 1.3),
            (5, 5.8, 0, 4),
            (5.5, 0.9, 0, 2.1),
            (6, 0, 0, 0.55),
            (7, 0, 0, 0),
        ],
        STOW: [
            (0, 0, 0, 0),
            (1, 0, 0, 0.3),
            (2, 0, 0, 0.5),
            (3, 1, 0, 2.5),
            (3.5, 4, 0, 4),
            (4, 7, 0, 5),
            (4.5, 11.5, -1, 1.4),
            (5, 7.6, 0, -1.4),
            (5.5, 3.8, 0, -2.1),
            (6, 0, 0, -1),
            (7, 0, 0, 0),
        ],
    }
    knots, *cols = np.array(points[name]).T
    return PchipInterpolator(knots, np.array(cols).T)(t.clip(knots[0], knots[-1]))


def solve(anchors, shift):
    # A succession of damped Jacobian updates can accommodate the wider sweep
    # around the hip without lengthening the arm or twisting the wrist.
    segments = np.diff(anchors, axis=1)
    turns = np.broadcast_to(np.eye(3), segments.shape + (3,)).copy()
    for _ in range(14):
        moved = (turns @ segments[..., None])[..., 0]
        error = shift - (moved - segments).sum(1)
        jac = -skew(moved).transpose(0, 2, 1, 3).reshape(len(shift), 3, 9)
        step = np.linalg.solve(
            jac @ jac.transpose(0, 2, 1) + 4 * np.eye(3), error[..., None]
        )
        candidate = (jac.transpose(0, 2, 1) @ step).reshape(segments.shape)
        turns = (
            exp(
                candidate
                / np.maximum(np.linalg.norm(candidate, axis=2, keepdims=True) / 0.16, 1)
            )
            @ turns
        )
    return turns


def guide(tr, a, w, clip, px, edited):
    name = clip["name"]
    frames = len(clip["extras"]["frames"])
    steps = (len(w) - 2) // (frames - 1)
    if len(w) != 12 * (frames - 1) + 2:
        raise ValueError(f"{name} requires the twelve-way town playback samples")
    time = np.arange(len(w)) / steps
    if name in (EQUIP, STOW):
        grip = w[:, a.names["LeftGrasp"], :3, 3]
        b = w[:, a.names["Bow"]]
        target = grip - limb_offset(b, name, time)
        amount = offset(name, time)
        # Match the translation of the arm while the hand is closed.
        active = time >= 1.75 if name == EQUIP else time <= 6.25
        shift = amount / px
        shift[active] = target[active] - b[active, :3, 3]
        for part in ("Bow", "Upper string", "Lower string"):
            edited[a.names[part], "translation"] = tr[part, "translation"] + shift
    if name in (LOAD, UNLOAD):
        p, q = tr["Arrow", "translation"].copy(), tr["Arrow", "rotation"].copy()
        scale = tr["Arrow", "scale"].copy()
        start = round(1.33 * steps)
        idx = np.arange(start, round(2.75 * steps) + 1)
        if name == UNLOAD:
            idx = 4 * steps - idx
            scale[:] = 0
            scale[: idx[0] + 1] = tr["Arrow", "scale"][0]
        else:
            scale[start : 2 * steps] = tr["Arrow", "scale"][2 * steps]
        hand = w[idx, a.names["RightGrasp"], :3, 3]
        # Fit a shared outbound arc past the inside of the bracer. Use the
        # reverse path for the shorter sequence that returns the arrow.
        knots = np.array(
            [
                [16, 0.34, -0.79, 0.50],
                [19, 0.30, -0.86, 0.42],
                [21, 0.41, -0.88, 0.26],
                [23, 0.61, -0.79, 0.08],
                [24, 0.68, -0.73, 0.03],
                [25, 0.65, -0.70, 0.20],
                [26, 0.48, -0.72, 0.44],
                [27, 0.24, -0.71, 0.66],
                [28, 0, -0.66, 0.75],
                [30, -0.41, -0.62, 0.67],
                [33, -0.62, -0.51, 0.60],
            ]
        )
        directions = PchipInterpolator(knots[:, 0], knots[:, 1:])(
            12 * (start + np.arange(len(idx))) / steps
        )
        p[idx] = hand
        anchor = q[2 * steps].copy()
        for i, k in enumerate(idx):
            # Retain the roll at pickup until the shaft has left the quiver.
            outside = k > 2 * steps if name == LOAD else k < 2 * steps
            rotation = Rotation.from_quat(q[k] if outside else anchor)
            axis = rotation.as_matrix()
            target = directions[i]
            direction = target / np.linalg.norm(target)
            delta = turn(axis[None, :, 1], direction[None])[0]
            q[k] = (Rotation.from_rotvec(delta) * rotation).as_quat()
        if name == UNLOAD:
            p[idx[0] + 1 :] = w[idx[0] + 1, a.names["RightGrasp"], :3, 3]
            q[idx[0] + 1 :] = q[idx[0]]
        else:
            p[: idx[0]] = p[idx[0]]
            q[: idx[0]] = q[idx[0]]
        edited[a.names["Arrow"], "translation"] = p
        edited[a.names["Arrow"], "rotation"] = q
        edited[a.names["Arrow"], "scale"] = scale


def fetch(w, a, px, name, time):
    t = time if name == LOAD else 4 - time
    # Lower the palm over the outermost fletching before lifting the shaft.
    hand = w[:, a.names["RightGrasp"], :3, 3]
    pouch = w[:, a.names["Quiver"]]
    goal = pouch[:, :3, 3] + pouch[:, :3, :3] @ np.array([0.055, 0.46, 0])
    strength = np.clip((t - 0.05) / 1.07, 0, 1)
    strength *= np.clip((2 - t) / 0.68, 0, 1)
    closure = np.clip((t - 0.85) / 0.48, 0, 1) * (t <= 2)
    return np.column_stack((closure, strength[:, None] * (goal - hand) * px))
