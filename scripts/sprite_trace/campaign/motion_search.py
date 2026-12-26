"""Fit the sentry's pole balance, unarmed search gestures and noble sword work."""

from itertools import pairwise

import numpy as np
from scipy.spatial.transform import Rotation

import motion_guis as noble
from armfit import align, arm_pose, unit
from lean_out import IN, LOOK, OUT
from refine_guards import hull, refine
from repair_guards import observations, set_arm
from repair_mounted import _dimensions, _hand, _put, blade
from revisit_nobles import _body

CHARGE = "TransitionCharging"
EXECUTE = "ExecutingSword"
SEARCH = "Searching"


def select(bank, actions):
    if bank.startswith("Guard B"):
        return {IN, OUT, LOOK, SEARCH} & actions, _guard, ()
    if bank not in ("Sherif", "sherif", "Longchamp"):
        return set(), _sword, ()
    names = (
        noble.STOWED
        | noble.THRUST
        | {
            noble.RISE,
            noble.LOW,
            CHARGE,
            "ParryingLowLeftSmalltalk",
            "ParryingLowRightSmalltalk",
            "StrikingRoundRightSword",
            "StrikingSemiroundRightSword",
            "StrikingDownSword",
        }
    )
    if bank == "Longchamp":
        names |= {EXECUTE, "ParryingRightSmalltalk", "ParryingLeftSmalltalk"}
    return names & actions, _sword, ()


def _guard(bank, clip, actor, tracks, original):
    bind, h, px = _dimensions(actor, bank)
    ref = "Guard B00"
    search = clip.name == SEARCH
    source = SEARCH if search else IN
    pole = observations(ref, source)
    for i in range(len(clip.extras["frames"])):
        if search:
            k = min(i, 7 - i)
            pose = (
                [28, 26, 24, 24][k],
                [0.58, 1.06, 1.49, 1.55][k],
                [-0.22, -0.13, -0.24, -0.26][k],
                (5, -3),
                (5, 5),
            )
            _body(actor, tracks, i, bind, px, pose)
            center, axis, _, _ = pole[k]
            right = center - axis * 10
            left = [center + axis * 4, (2, 19, 21), (3, 7, 23), (-3, 6, 21)][k]
        else:
            k = 3 if clip.name == LOOK else i if clip.name == IN else 3 - i
            yaw = [0, 0.13, 1.08, 1.43][k]
            _body(actor, tracks, i, bind, px, (29, 0.05, 0, (5, 0), (5, 0)))
            tracks["Hips", "translation"][i, 2] += [0, 1, 7, 9][k] * 100 / px
            for bone, turn in (
                ("Hips", Rotation.from_euler("y", yaw)),
                ("Spine02", Rotation.from_euler("x", 0.17 * k)),
                ("neck", Rotation.from_euler("yx", [-yaw, 0.04])),
            ):
                q = tracks[bone, "rotation"][i]
                q[:] = (turn * Rotation.from_quat(q)).as_quat()
            center, axis, _, _ = pole[k]
            left = center + axis * [10, 10, 9, 7][k]
            right = [(-9, 29, 3), (-11, 33, 10), (-5, 40, 22), (0, 46, 19)][k]
        tracks["Pole", "rotation"][i] = Rotation.from_matrix(
            align([0, 1, 0], axis)
        ).as_quat()
        tracks["Pole", "translation"][i] = (center - 5 * axis) / px
        m = actor.transforms({key: v[i] for key, v in tracks.items()})
        for side, goal in (("Right", right), ("Left", left)):
            set_arm(actor, tracks, i, m, bind, h, side, np.array(goal) / px)
        target = (
            hull(ref, LOOK, i)
            if clip.name == LOOK and 0 < i < 5
            else hull(ref, source, k)
        )
        if target and search and k:
            # One hand holds the spear, leaving the other free to search.
            # Use the single-wrist constraint with an independent grip anchor.
            anchors = tracks.copy()
            anchors["Sword", "translation"] = np.tile(right / px, (7, 1))
            anchors["Sword", "rotation"] = tracks["Pole", "rotation"]
            refine(actor, anchors, i, px, target, True, False)
        elif target:
            refine(
                actor, tracks, i, px, target, False, False, preserve_hands=not search
            )

    _ease_roll(actor, tracks)


def _stance(name, k, n):
    if name == CHARGE:
        return [
            (30, 0.54, -0.48, (6, 14), (14, -16)),
            (29, 0.45, -0.76, (6, 6), (15, -12)),
            (27, 0.44, -0.91, (6, -5), (11, 6)),
            (30, 0.45, -0.63, (7, -14), (9, 14)),
            (27, 0.78, 0.28, (10, -15), (6, 9)),
            (27, 0.78, 0.28, (10, -15), (6, 9)),
            (26, 0.73, 0.68, (11, -5), (5, 5)),
            (26, 0.47, 0.86, (5, 11), (5, -9)),
            (27, 0.32, 0.78, (5, 11), (5, -9)),
            (28, 0.39, 0.73, (5, 11), (5, -9)),
        ][k]
    if name == EXECUTE:
        pitch, turn = [
            (0.39, 0.73),
            (0.25, -0.13),
            (-0.58, -0.71),
            (0.27, 0.4),
            (1.2, 1.1),
            (1.2, 1.1),
            (0.62, 0.64),
            (0.39, 0.73),
        ][k]
        return (25 if k in (4, 5) else 28, pitch, turn, (5, 11), (5, -9))
    if name == noble.LOW:
        return noble._drawn_pose(name, [0, 2, 3, 4, 4, 6, 0][k])
    if name in noble.THRUST and n == 6:
        name = "StrikingStraightSword"
    return noble._drawn_pose(name, k)


def _line(bank, name, k):
    if name == noble.RISE:
        if k == 0:
            return (-6, 8, -3, 14, 9, -22)
        if bank == "Longchamp":
            if k == 3:
                return (-4, 16, 12, 16, 14, 17)
        elif k == 1:
            return (-9, 6, -9, 4, 22, 5)
    if name == EXECUTE and k == 2:
        return (1, 55, -18, 1, 35, -18)
    if name == "ParryingLowLeftSmalltalk" and k in (3, 4) and bank != "Longchamp":
        return (-7, 23, 19, 0, 6, 27)
    if name == CHARGE and k < 3:
        # The hand stays on the hilt while the blade clears the sheath.
        return (7, 32, 5) if k < 2 else (8, 40, 14)
    line = blade(bank, name, k)
    if line is None or line[6] < 5 or not 11 <= line[7] <= 26:
        return None
    d = unit(line[3:6] - line[:3])
    return np.r_[line[:3] - 4 * d, line[3:6]]


def _sword(bank, clip, actor, tracks, original):
    name = clip.name
    if name in noble.STOWED:
        noble.repair(bank, clip, actor, tracks, original)
        return
    bind, h, px = _dimensions(actor, bank)
    n = len(clip.extras["frames"])
    for k in range(n):
        target = hull(bank, name, k)
        line = _line(bank, name, k)
        if line is None:
            if target:
                refine(actor, tracks, k, px, target, False, False, preserve_hands=True)
            continue
        pose = _stance(name, k, n)
        m = _body(actor, tracks, k, bind, px, pose)
        if name == noble.RISE and k < 4:
            tracks["Hips", "translation"][k, 2] -= 400 / px
            m = actor.transforms({key: v[k] for key, v in tracks.items()})
        left = (10, 30, -4)
        if name.startswith("ParryingLow") and name.endswith("Smalltalk"):
            left = (10, pose[0] + 1, -6)
        if name == noble.RISE:
            left = [
                (10, 6, -3),
                (10, 13, 6),
                (10, 19, 10),
                (10, 19, 12),
                (9, 26, 15),
                (12, 29, 14),
                (12, 32, 5),
                left,
            ][k]
        grip = _hand(actor, bind, m, h, tracks, k, "Right", np.array(line[:3]) / px)
        _hand(actor, bind, m, h, tracks, k, "Left", np.array(left) / px)
        angle = 0.16 if name == noble.RISE and k < 5 else 0.84
        outward = Rotation.from_euler("x", np.pi / 2 - angle).as_matrix()
        belt = np.array([7, pose[0] + 1, 2]) / px
        if name == CHARGE and k < 3:
            if k < 2:
                belt = grip - outward[:, 1] * 3 / px
            aim = unit(belt - grip)
            outward = align([0, 1, 0], -aim)
        else:
            aim = unit(np.array(line[3:6]) / px - grip)
        _put(tracks, k, "Scabbard", belt, outward)
        _put(tracks, k, "Sword", grip, align([0, 1, 0], aim))
        if target:
            refine(actor, tracks, k, px, target, True, name == CHARGE and k < 3)
        if name == noble.RISE and k <= 4:
            noble._seated_legs(actor, tracks, k, bind)
        # Guide the right elbow around the chest before the blade swings
        # outwards. Keep the final wrist center and the blade on their trace.
        if (name == CHARGE and k == 3) or (name in noble.THRUST and k == 2 and n == 6):
            m = actor.transforms({key: v[k] for key, v in tracks.items()})
            palm = tracks["Sword", "translation"][k]
            pole = np.array([-2, 1.0, 0.0] if name == CHARGE else [-2, -0.4, 1.0])
            for (j, key), r in arm_pose(actor, m, bind, h, "Right", palm, pole).items():
                tracks[actor.nodes[j].name, key][k] = Rotation.from_matrix(r).as_quat()
    noble._damp(tracks, name)
    if name == noble.RISE:
        # Start from the lying pose. Fitting the seated knees to this key
        # shortens the legs and hides the raised sword behind the chest.
        for key, values in original.items():
            tracks[key][0] = values[0]
    _ease_roll(actor, tracks)


def _ease_roll(actor, tracks, sides=("Right", "Left")):
    """Redistribute roll along the arm while locking elbow, wrist and palm."""
    angles = np.deg2rad(np.arange(-72, 73, 18))
    u, v = np.meshgrid(angles, angles)
    neutral = u.size // 2
    for side in sides:
        keys = [side + b for b in ("Arm", "ForeArm", "Hand")]
        q = [tracks[key, "rotation"][:-1] for key in keys]

        def axial(name, roll):
            axis = unit(np.array(actor.nodes[actor.names[name]].translation))
            return Rotation.from_rotvec(roll.reshape(-1, 1) * axis)

        arm = axial(keys[1], u)
        wrist = axial(keys[2], v)
        # Axial rotations cancel at the following joint. Penalize both
        # extreme local changes and departure from the traced rest pose.
        candidates = []
        for a, b, c in zip(*map(Rotation.from_quat, q)):
            candidates.append(
                np.array(
                    [
                        (a * arm).as_quat(),
                        (arm.inv() * b * wrist).as_quat(),
                        (wrist.inv() * c).as_quat(),
                    ]
                )
            )
        cost = np.full(u.size, np.inf)
        cost[neutral] = 0
        penalty = 0.23 * (u * u + v * v).ravel()
        back = []
        for a, b in pairwise(candidates):
            dot = np.abs(a @ b.transpose(0, 2, 1))
            delta = 2 * np.arccos(np.clip(dot, 0, 1))
            total = cost[:, None] + (delta**2 + 0.32 * delta**4).sum(axis=0)
            back.append(total.argmin(axis=0))
            cost = total.min(axis=0) + penalty
        state = neutral
        for i in reversed(range(len(candidates))):
            for bone, chosen in zip(q, candidates[i][:, state]):
                bone[i] = chosen
            if i:
                state = back[i - 1][state]
