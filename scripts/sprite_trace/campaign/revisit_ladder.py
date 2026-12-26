"""Rebuild the standing phase of long ladder transitions from each rig's idle."""

import numpy as np
from scipy.spatial.transform import Rotation

from batches import height
from refine_soldiers import distances, fit, world
from refine_staff import apply_pose
from repair_cast import tracks_for
from repair_civilians import _ladder_seed
from repair_guards import set_arm
from repair_soldiers import catalog

DOWN = "TransitionWaitingCrouchedClimbingLadderDown"
UP = "TransitionClimbingLadderUpWaitingCrouched"
LADDER = {
    DOWN: DOWN,
    UP: UP,
    "TransitionWaitingUprightClimbingLadderDownAlerted": DOWN,
    "TransitionClimbingLadderUpWaitingUprightAlerted": UP,
}


def repair(bank, action, actor, tracks):
    if action not in LADDER:
        return
    count = len(tracks["Hips", "translation"]) - 1
    down = LADDER[action] == DOWN
    if count != (9 if down else 8):
        return
    # In the longer transitions the first two poses are still upright.
    # Reuse the rig's own equipment and stance before bending over the lip.
    prev = {key: t.copy() for key, t in tracks.items()}
    _ladder_seed(actor, LADDER[action], tracks, count)
    key = catalog()[bank]["actions"][action]["id"]
    scale = height(bank) / np.ptp(actor.skin(actor.transforms())[:, 1])
    bind = actor.transforms()
    h = height(bank) / scale
    rest = tracks_for(
        actor, next(c for c in actor.a.animations if c.name == "WaitingUpright")
    )
    neutral = world(actor, rest, 0)
    for step in range(count):
        k = step if down else count - 1 - step
        if step >= 5:
            for name in tracks:
                tracks[name][k] = prev[name][k]
            if not bank.startswith(("Guard ", "Archer")):
                continue
        old = world(actor, tracks, k)
        fields = distances(bank, key, k)
        if len(fields) != 16:
            raise ValueError((bank, action, k))
        x = fit(actor, tracks, k, fields, scale, np.zeros((2, 3)), True)
        apply_pose(actor, tracks, k, x, scale)
        new = world(actor, tracks, k)
        for name, path in tracks:
            if path != "scale" or not tracks[name, path][k].any():
                continue
            base = "Hips" if name in ("Sword", "Scabbard") else "Spine02"
            j = actor.names[base]
            t = tracks[name, "translation"][k]
            q = tracks[name, "rotation"][k]
            if name == "Pole":
                # Preserve the measured shaft angle while moving the elbow
                # and sliding the palm to the closest reachable point.
                t[:] = prev[name, "translation"][k]
                q[:] = prev[name, "rotation"][k]
                d = Rotation.from_quat(q).apply([0, 1, 0])
                side = "Right" if bank.startswith("Guard A") else "Left"
                wrist = new[actor.names[side + "Hand"], :3, 3]
                goal = t + d * np.clip((wrist - t) @ d, -0.31 * h, 0.31 * h)
                set_arm(actor, tracks, k, new, bind, h, side, goal)
                m = world(actor, tracks, k)
                hand = m[actor.names[side + "Hand"], :3, 3]
                v = hand - m[actor.names[side + "ForeArm"], :3, 3]
                t += hand + 0.032 * h * v / np.linalg.norm(v) - goal
                continue
            if name in ("Crossbow", "Shield"):
                if step > 1:
                    old = world(actor, prev, k)
                    t[:] = prev[name, "translation"][k]
                    q[:] = prev[name, "rotation"][k]
                hand = min(
                    (actor.names[s + "Hand"] for s in ("Left", "Right")),
                    key=lambda i: np.linalg.norm(old[i, :3, 3] - t),
                )
                t += new[hand, :3, 3] - old[hand, :3, 3]
                continue
            if bank.startswith("Archer") and base == "Spine02":
                # The bow, quiver and string keep the same local alignment
                # as the wearer pitches forward over the edge.
                t[:] = rest[name, "translation"][0]
                q[:] = rest[name, "rotation"][0]
                shift = new[j] @ np.linalg.inv(neutral[j])
            else:
                shift = new[j] @ np.linalg.inv(old[j])
            t[:] = shift[:3, :3] @ t + shift[:3, 3]
            q[:] = (
                Rotation.from_matrix(shift[:3, :3]) * Rotation.from_quat(q)
            ).as_quat()


# Hilt and outward blade direction in descending order. The blade passes
# from above the head to the right of the knees while the left hand reaches
# for a rung. The last pose uses the ladder's lower anchor.
GREATSWORD = (
    (-1, 34, 8, 0.90, 0.35, -0.27),
    (2, 47, 8, 0.08, 0.72, -0.69),
    (-22, 40, -15, 0.68, 0.73, -0.02),
    (-23, 10, 12, -0.24, 0.54, 0.8),
    (-14, 8, 7, -0.05, -0.03, 1),
    (-5, 4, 8, 0.29, 0.38, 0.88),
    (-3, 4, 4, 0.99, 0.17, 0.02),
    (-3, 4, 1, 0.97, 0.21, -0.09),
    (-3, 53, 14, 1, -0.01, -0.09),
)


def greatsword(bank, action, actor, tracks):
    from armfit import align, unit

    bind = actor.transforms()
    h = np.ptp(actor.skin(bind)[:, 1])
    scale = height(bank) / h
    n = len(tracks["Sword", "rotation"]) - 1
    for k in range(n):
        step = k if LADDER[action] == DOWN else n - 1 - k
        row = np.array(GREATSWORD[step])
        axis = unit(row[3:])
        center = row[:3] / scale
        m = world(actor, tracks, k)
        two = step < 2
        if not two and step < 5:
            reach = [(13, 28, -6), (10, 9, 10), (10, 7, 15)][step - 2]
            set_arm(actor, tracks, k, m, bind, h, "Left", np.array(reach) / scale)
        set_arm(
            actor,
            tracks,
            k,
            m,
            bind,
            h,
            "Right",
            center - 0.04 * h * axis if two else center,
        )
        m = world(actor, tracks, k)
        hand = m[actor.names["RightHand"], :3, 3]
        elbow = m[actor.names["RightForeArm"], :3, 3]
        center = hand + 0.032 * h * unit(hand - elbow)
        if two:
            center += 0.04 * h * axis
            set_arm(actor, tracks, k, m, bind, h, "Left", center + 0.04 * h * axis)
        tracks["Sword", "translation"][k] = center
        tracks["Sword", "rotation"][k] = Rotation.from_matrix(
            align([0, 1, 0], axis)
        ).as_quat()
        tracks["Sword", "scale"][k] = [1, 35 / (height(bank) * 0.614), 1]


def axe(bank, action, actor, tracks):
    from armfit import unit
    from repair_mounted import _dimensions, _hand, _put

    # The upper hand stays on the haft while the lower hand lets go.
    # From the fourth pose the butt sweeps to the right of the character.
    targets = [
        (-7, 31, 12, -0.80, 0.55, 0.26),
        (-7, 28, 17, -0.25, 0.93, 0.26),
        (-9, 25, 20, 0.32, 0.94, 0.06),
        (-15, 9, 12, 0.55, 0.04, 0.84),
        (-15, 8, 10, 0.72, 0.01, 0.69),
        (-15, 7, 9, 0.85, 0.06, 0.52),
        (-14, 4, 7, 0.98, 0.12, 0.17),
        (-12, 14, 8, 0.99, 0.08, 0.08),
        (-10, 51, 17, 0.98, -0.12, -0.16),
    ]
    bind, h, scale = _dimensions(actor, bank)
    n = len(tracks["Axe", "rotation"]) - 1
    for k in range(n):
        step = k if LADDER[action] == DOWN else n - 1 - k
        row = np.array(targets[step])
        axis = unit(row[3:])
        m = world(actor, tracks, k)
        r = _hand(actor, bind, m, h, tracks, k, "Right", row[:3] / scale)
        if step == 0:
            _hand(actor, bind, m, h, tracks, k, "Left", r - axis * 10 / scale)
        elif step < 5:
            goal = [9, 27 if step < 3 else 10, 13]
            _hand(actor, bind, m, h, tracks, k, "Left", np.array(goal) / scale)
        edge = np.array([0.0, 1.0, 0.0]) if step != 8 else np.array([0.0, 0.0, 1.0])
        edge = unit(edge - (edge @ axis) * axis)
        offset = -4 if step < 2 else -9
        _put(
            tracks,
            k,
            "Axe",
            r + axis * offset / scale,
            np.stack([edge, axis, np.cross(edge, axis)], 1),
        )
