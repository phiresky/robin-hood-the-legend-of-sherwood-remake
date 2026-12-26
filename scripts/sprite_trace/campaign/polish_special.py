"""Refit the sword-cleaning and shield inspection gestures."""

from functools import cache

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import align, unit
from batches import height
from refine_guards import hull, refine
from repair_guards import catalog, set_arm
from repair_soldiers import line


@cache
def blade(action, i):
    bank = "Soldier B00"
    return line(bank, catalog()[bank]["actions"][action]["id"], i)


def legs(actor, M, tracks, i, px, progress):
    # The seated soldier draws his feet under his knees as he backs up.
    for side, sign in [("Left", 1), ("Right", -1)]:
        ids = [actor.names[side + n] for n in ("UpLeg", "Leg", "Foot")]
        hip, knee, ankle = M[ids, :3, 3]
        target = np.array([sign * 6, 5, -6 if sign > 0 else -11]) / px
        target = ankle + (target - ankle) * progress
        u = knee - hip
        v = ankle - knee
        a, b = np.linalg.norm(u), np.linalg.norm(v)
        axis = unit(target - hip)
        reach = min(np.linalg.norm(target - hip), a + b - 0.001)
        x = (a * a + reach * reach - b * b) / (2 * reach)
        pole = np.array([0.18 * sign, 0, 1.0])
        upper = axis * x + unit(pole - axis * (axis @ pole)) * np.sqrt(
            max(0, a * a - x * x)
        )
        lower = axis * reach - upper
        parent = M[actor.names["Hips"], :3, :3]
        for j, rot in zip(ids, [align(u, upper), align(v, lower), np.eye(3)]):
            world = rot @ M[j, :3, :3]
            tracks[actor.nodes[j].name, "rotation"][i] = Rotation.from_matrix(
                np.linalg.solve(parent, world)
            ).as_quat()
            parent = world


def repair(bank, action, actor, tracks):
    if not bank.startswith(("Soldier A", "Soldier B")) or "Special" not in action:
        return
    bind = actor.transforms()
    H = np.ptp(actor.skin(bind)[:, 1])
    px = height(bank) / H
    ref = bank[:-2] + "00"
    n = len(tracks["Hips", "translation"]) - 1
    for i in range(n):

        def matrices(i=i):
            return actor.transforms({k: v[i] for k, v in tracks.items()})

        M = matrices()
        if bank.startswith("Soldier A"):
            # Broad face toward the camera, with the point below the forearm.
            center = np.array([7.0, 34.0, 10.0]) / px
            tracks["Shield", "translation"][i] = center
            tracks["Shield", "rotation"][i] = Rotation.from_euler(
                "yxz", [21, -10, 17], degrees=True
            ).as_quat()
            set_arm(
                actor,
                tracks,
                i,
                M,
                bind,
                H,
                "Left",
                center + np.array([-2, 3, -2]) / px,
            )
            continue
        row = blade(action, i)
        if row is None:
            continue
        axis = unit(row[3:6])
        grip = row[:3].copy()
        k = 7 if action == "Special" else i if action.endswith("Special") else n - 1 - i
        sit = [0, 0.06, 0.24, 0.53, 0.83, 0.94, 1, 1][k]
        # Lift the cleaning stroke over the lap along the camera's depth axis.
        grip += np.array([-1, 2.4, 4.0]) * max(0, k - 5) / 2
        hips = np.array([0, 32 - 8 * sit, [0, -1, -6, -12, -17, -19, -20, -22][k]]) / px
        tracks["Hips", "translation"][i] += np.linalg.solve(
            M[actor.names["Armature"], :3, :3], hips - M[actor.names["Hips"], :3, 3]
        )
        M = matrices()
        legs(actor, M, tracks, i, px, sit)
        tracks["Sword", "rotation"][i] = Rotation.from_matrix(
            align(np.array([0, 1.0, 0]), axis)
        ).as_quat()
        tracks["Sword", "translation"][i] = grip / px
        tracks["Sword", "scale"][i] = [1.4, 1.0, 1.95]
        # The free hand slides along the blade during polishing.
        slide = (
            14 + 6 * np.cos(i * np.pi / 2)
            if action == "Special"
            else 2 + 12 * max(0, k - 4) / 3
        )
        for side, offset in [("Left", slide), ("Right", -2)]:
            set_arm(actor, tracks, i, M, bind, H, side, (grip + axis * offset) / px)
        target = hull(ref, action, i)
        if target is not None:
            # Treat the longsword as a two-handed shaft for the contact solve.
            fitted = dict(tracks)
            for path in ("translation", "rotation"):
                fitted["Pole", path] = tracks["Sword", path]
            refine(actor, fitted, i, px, target, False, False)
