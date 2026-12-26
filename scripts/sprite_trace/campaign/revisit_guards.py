"""Reinstate the guards' polearms during the peasant's shoulder carry."""

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import align
from batches import height
from refine_guards import hull, refine
from repair_guards import observations, set_arm

LIFT = "BeingLiftedPeasantC"
CARRY = "BeingCarriedPeasantC"
DROP = "BeingDroppedPeasantC"


def repair(bank, action, actor, tracks):
    if not bank.startswith(("Guard A", "Guard B")) or action not in (LIFT, CARRY, DROP):
        return
    ref = bank[:-2] + "00"
    rows = observations(ref, LIFT)
    large = bank.startswith("Guard A")
    bind = actor.transforms()
    H = np.ptp(actor.skin(bind)[:, 1])
    px = height(bank) / H
    phases = {LIFT: [0, 1, 2], CARRY: [2], DROP: [2, 1, 0]}[action]
    n = len(phases) + 1
    # The carry clips have no weapon channels in the base rig.
    tracks["Pole", "scale"] = np.full(
        (n, 3), (85 / 1.606 if large else 66 / 1.256) / height(bank), dtype="f"
    )
    tracks["Pole", "rotation"] = np.tile(np.array([0, 0, 0, 1], dtype="f"), (n, 1))
    tracks["Pole", "translation"] = np.zeros((n, 3), dtype="f")
    for i, k in enumerate(phases):
        center, axis, _, _ = rows[k]
        # The axe head swings over the hand as he folds over the carrier.
        forward = large and k == 0
        if (axis[2] > 0) != forward:
            axis = -axis
        if large and k == 1:
            center = center + 4 * axis
        if not large and k == 0:
            # At pickup the near end overlaps a boot, biasing a line fit.
            # Triangulate the two exposed tips from facings 2, 4, 8 and 12.
            near = np.array([-6.0, 17.0, 16.0])
            far = np.array([-30.0, 25.0, -47.0])
            center = (near + far) / 2
            axis = (far - near) / np.linalg.norm(far - near)
        orient = Rotation.from_matrix(align(np.array([0.0, 1.0, 0.0]), axis))
        if large:
            orient *= Rotation.from_euler("y", 90, degrees=True)
        tracks["Pole", "rotation"][i] = orient.as_quat()
        tracks["Pole", "translation"][i] = (center - 5 * axis) / px
        M = actor.transforms({key: v[i] for key, v in tracks.items()})
        if k == 0:
            # His head dips toward the dangling arm before the lift.
            pivot = M[actor.names["Spine02"], :3, 3]
            head = M[actor.names["Head"], :3, 3]
            desired = np.array([-21.0, 37.0, -11.0]) / px
            turn = align(head - pivot, desired - pivot)
            local = np.linalg.solve(
                M[actor.names["Hips"], :3, :3], turn @ M[actor.names["Spine02"], :3, :3]
            )
            tracks["Spine02", "rotation"][i] = Rotation.from_matrix(local).as_quat()
            M = actor.transforms({key: v[i] for key, v in tracks.items()})
        goals = []
        for side in ("Right", "Left"):
            start = M[actor.names[side + "Arm"], :3, 3] * px
            t = (start - center) @ axis
            goal = center + np.clip(t, -22, 22) * axis
            if k == 0 and ((side == "Right") != large):
                goal = start + [0, -18, -2]
            goals.append(goal)
            set_arm(actor, tracks, i, M, bind, H, side, goal / px)
        target = hull(ref, LIFT, k)
        if target is not None and not k:
            # At pickup only one hand holds the weapon. Use the line through
            # the two hand targets as the temporary constraint for the fit.
            temp = dict(tracks)
            for path in ("rotation", "translation"):
                temp["Pole", path] = tracks["Pole", path].copy()
            temp["Pole", "translation"][i] = goals[0] / px
            between = goals[1] - goals[0]
            temp["Pole", "rotation"][i] = Rotation.from_matrix(
                align(np.array([0.0, 1.0, 0.0]), between / np.linalg.norm(between))
            ).as_quat()
            refine(actor, temp, i, px, target, False, False)
            M = actor.transforms({key: v[i] for key, v in tracks.items()})
            side = "Right" if large else "Left"
            wrist = M[actor.names[side + "Hand"], :3, 3] * px
            set_arm(
                actor,
                tracks,
                i,
                M,
                bind,
                H,
                side,
                (center + axis * ((wrist - center) @ axis)) / px,
            )
        elif target is not None:
            refine(actor, tracks, i, px, target, False, False)
    for path in ("scale", "rotation", "translation"):
        track = tracks["Pole", path]
        track[-1] = track[-2]
