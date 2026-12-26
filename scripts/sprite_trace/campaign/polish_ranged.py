"""Align the aiming posture, hand contact and projectile release to the sprite shots."""

from functools import partial

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import align
from refine_ranged import _grasp, _stance
from repair_ranged import _arm, _bow, _put


def repair(bank, action, actor, tracks):
    if not action.startswith(
        (
            "AimingWithBow",
            "ShootingWithBow",
            "TransitionRaisingBow",
            "TransitionLoweringBow",
        )
    ):
        return
    cross = bank.startswith("Crossbowman")
    merry = bank == "MerryManBow"
    if not (cross or merry or bank.startswith("Archer")):
        return
    lean = "Leaning" in action
    shoot = action.startswith("Shooting")
    height = 1.76 if cross else 1.71 if merry else 1.78
    n = len(tracks["Hips", "translation"]) - 1
    bind = actor.transforms()
    for k in range(n):
        phase = k / max(1, n - 1)
        if "Lowering" in action:
            phase = 1 - phase
        if not action.startswith("Transition"):
            phase = float(action.endswith("Up"))
        down = (1 - phase) if lean and not merry else 0
        if shoot and k >= 2:
            down *= 0.45 if k == 2 else 0
        # The downward shot raises to level. The Merry Man uses a level
        # shot for both actions. A regular raise ends above the horizon.
        up = phase if not lean else 0
        if shoot and k == 3:
            up = 0
        if not merry:
            tracks["Hips", "translation"][k, 2] -= 100 * 2.5 / 32
        world = actor.transforms({a: v[k] for a, v in tracks.items()})
        # Horizontal ankle landmarks in sprite pixels, triangulated across
        # sixteen views. Preserve foot height when narrowing the stance.
        targets = (
            ([6, 0, 4], [-6, 0, -1])
            if cross
            else ([-2, 0, 6], [0, 0, -8])
            if not merry
            else ([-3, 0, 11], [2, 0, -10])
        )
        root = world[actor.names["Hips"], :3, :3]
        for side, goal in zip(("Left", "Right"), targets):
            thigh = world[actor.names[side + "UpLeg"]]
            ankle = world[actor.names[side + "Foot"], :3, 3]
            dest = np.array(goal) / 32
            dest[1] = ankle[1]
            offset = ankle - thigh[:3, 3]
            rot = align(offset, dest - thigh[:3, 3])
            tracks["Hips", "translation"][k, 1] += 50 * (offset - rot @ offset)[1]
            tracks[side + "UpLeg", "rotation"][k] = Rotation.from_matrix(
                np.linalg.solve(root, rot @ thigh[:3, :3])
            ).as_quat()
        world = actor.transforms({a: v[k] for a, v in tracks.items()})
        if cross:
            head = [-4, 36 - down, 3 + 3 * down]
            world = _stance(actor, tracks, k, world, np.array(head) / 32)

        arm = partial(_arm, actor, tracks, world, bind, height, k)

        if cross:
            recoil = (0, 1, 0.6, 0)[k] if shoot else 0
            pitch = 15 * down - 3 * recoil
            axes = Rotation.from_euler("x", pitch, degrees=True).as_matrix()
            p = np.array([-6, 35 - 3 * down + recoil, 17 - 1.5 * recoil]) / 32
            front = axes @ [0, -0.031, 0.105]
            rear = axes @ [0, -0.031, -0.145]
            for _ in range(6):
                p = _grasp(actor, world, "Left", p + front) - front
                p = _grasp(actor, world, "Right", p + rear) - rear
            arm("Left", p + front)
            arm("Right", p + rear, True)
            _put(tracks, k, "Crossbow", p, axes)
            continue
        if shoot and k == 3:
            p = arm("Left", tracks["Bow", "translation"][k])
            _bow(
                tracks,
                k,
                height,
                p,
                Rotation.from_quat(tracks["Bow", "rotation"][k]).as_matrix(),
                None,
            )
            continue
        # Keep a small cant on the released string so that the upper
        # string segment never points exactly opposite its bind axis.
        pitch = 30 * down - 21 * up + 0.5
        axes = Rotation.from_euler("x", pitch, degrees=True).as_matrix()
        anchor = np.array([-3, 43 - down, 4 + 3 * down]) / 32
        p = arm("Left", anchor + 0.74 * axes[:, 2])
        draw = None
        loaded = ("Arrow", "scale") in tracks and tracks["Arrow", "scale"][k].any()
        if loaded or not shoot:
            draw = arm("Right", anchor, True)
        else:
            arm("Right", anchor - [0, 0, 0.12], True)
        _bow(tracks, k, height, p, axes, draw)
