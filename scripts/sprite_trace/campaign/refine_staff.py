"""Refine staff wielders and Friar Tuck against the silhouettes around the weapon."""

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.spatial.transform import Rotation

from armfit import arm_pose
from batches import height
from refine_soldiers import BONES, VIEWS, distances, fit, world
from repair_staff import grasp, images, inputs, mace_grip, rig, shaft, silver, unit


def selected(bank, action):
    return (
        action.startswith(
            (
                "Striking",
                "Executing",
                "DyingSword",
                "StandingUpSword",
                "Hitting",
                "UsingLever",
                "ExtractingArrowSword",
                "Menacing",
                "ParryingLowSword",
                "TransitionRaisingSword",
                "TransitionLoweringSword",
            )
        )
        or (
            bank == "MerryManStaff"
            and (
                "Ladder" in action
                and "Transition" in action
                or action == "BeingCarriedLittleJohn"
                or "PeasantC" in action
                or action
                in (
                    "Rolling",
                    "TransitionWaitingSwordMenacing",
                    "TransitionMenacingWaitingSword",
                )
            )
        )
        or (bank == "LittleJohn" and action in ("DyingUpright"))
        or (
            bank == "Friar Tuck"
            and action
            in (
                "ParryingLowRightSmalltalk",
                "ParryingLowLeftSmalltalk",
                "BeingWeakSword",
            )
        )
    )


def apply_pose(actor, tracks, k, correction, scale):
    original = world(actor, tracks, k)
    lookup = actor.names
    root = original[lookup["Armature"], :3, :3]
    tracks["Hips", "translation"][k] += np.linalg.solve(root, correction[:3] / scale)
    parents = {
        child: i for i, node in enumerate(actor.nodes) for child in node.children
    }
    for bone, angular in zip(BONES, correction[3:].reshape(-1, 3), strict=True):
        parent = original[parents[lookup[bone]], :3, :3]
        delta = np.linalg.solve(
            parent, Rotation.from_rotvec(angular).as_matrix() @ parent
        )
        local = tracks[bone, "rotation"]
        local[k] = (
            Rotation.from_matrix(delta) * Rotation.from_quat(local[k])
        ).as_quat()


def palm(actor, pose, side, h):
    elbow, wrist = [pose[actor.names[side + x], :3, 3] for x in ("ForeArm", "Hand")]
    return wrist + 0.032 * h * unit(wrist - elbow)


def mace_target(actor, pose, views, point, h, scale, prior):
    """Use head highlights as the endpoint, then follow supported handle pixels."""
    wrist = palm(actor, pose, "Right", h)
    shoulder = pose[actor.names["RightArm"], :3, 3]
    return mace_grip(
        views,
        point,
        shoulder * scale,
        wrist * scale,
        0.30 * h * scale,
        0.185 * h * scale,
        prior,
    )


def grip_adjustment(actor, tracks, k, side, pose, target, bind, h):
    shoulder, elbow, wrist = [
        pose[actor.names[side + x], :3, 3] for x in ("Arm", "ForeArm", "Hand")
    ]
    pole = elbow - 0.5 * (shoulder + wrist)
    outward = -1 if side == "Right" else 1
    pole += h * np.array([0.02 * outward, -0.025, -0.02])
    patch = arm_pose(actor, pose, bind, h, side, target, pole)
    for (j, kind), rotation in patch.items():
        tracks[actor.nodes[j].name, kind][k] = Rotation.from_matrix(rotation).as_quat()


def copy_frame(actor, tracks, k, source, index, body_only=False):
    """Reuse the nearest authored stance or a duplicated source sprite key."""
    clip = next(c for c in actor.a.animations if c.name == source)
    for ch in clip.channels:
        name = actor.nodes[ch.target.node].name
        key = name, ch.target.path
        if key in tracks and (not body_only or name not in ("Mace", "Staff", "Pole")):
            tracks[key][k] = actor.get(clip.samplers[ch.sampler].output)[index]


def tuck_stance(actor, tracks, action, k):
    if action == "ExecutingSword":
        # The friar pauses upright with the mace raised. This passage
        # appears between two combat stances, before the leftward swing.
        if k in (0, 21, 22):
            copy_frame(actor, tracks, k, "WaitingSword", 0)
        elif 1 <= k <= 10:
            copy_frame(actor, tracks, k, "WaitingUpright", 0, True)
        elif 11 <= k <= 20:
            if k in (15, 16):
                copy_frame(actor, tracks, k, "StrikingLeftSmalltalk", 3)
            else:
                copy_frame(
                    actor,
                    tracks,
                    k,
                    "StrikingRoundLeftSword",
                    [1, 2, 3, 4, 0, 0, 6, 6, 7, 8][k - 11],
                )
        elif k >= 23:
            copy_frame(actor, tracks, k, "TransitionRaisingSword", k - 21)
    if action in ("StrikingRightSmalltalk", "StrikingLowRightSmalltalk") or (
        action == "HittingTarget" and k >= 4
    ):
        copy_frame(actor, tracks, k, "WaitingSword", 0, True)


def tuck_cross(action, k):
    """Raise the free sleeve behind Tuck while the mace sweeps across his chest."""
    if action == "HittingTarget":
        if k < 4:
            return None
        k -= 2
    elif action not in ("StrikingRightSmalltalk", "StrikingLowRightSmalltalk"):
        return None
    low = action != "StrikingRightSmalltalk"
    direction = (
        [0, 1, 0.1],
        [1, 0.75, -0.7],
        [0.25, 0.85, 0.4],
        [0.25, 0.50, 0.92],
        [0.25, 0.50, 0.92],
        [0, 0.9, 0.45],
    )[k]
    offhand = (
        [14, 30, -4],
        [14, 33, -7],
        [12, 35, -9],
        [11, 35, -10],
        [11, 35, -10],
        [13, 33, -8],
    )[k]
    if low and k in (3, 4):
        direction = [0.24, 0.42, 0.90]
    return unit(np.asarray(direction)), np.asarray(offhand)


def kick(actor, tracks, k, scale):
    """Plant the shaft and vault feet-first, matching the side and front keys."""
    from armfit import align

    # Positions and directions in the 33-degree sprite camera's world units.
    hip, lean, near, far = {
        5: ([1, 41, 4], 13, [1, -1, 0.1], [0, 0.5, 1]),
        6: ([3, 45, 13], -24, [0, 0.1, 1], [0, 0.65, 1]),
        7: ([8, 49, 22], -60, [0, -0.17, 1], [0, -0.09, 1]),
        8: ([8, 49, 22], -60, [0, -0.17, 1], [0, -0.09, 1]),
        9: ([3, 42, 12], -26, [0, -0.8, 0.22], [0, 0.3, 1]),
    }[k]
    copy_frame(actor, tracks, k, "WaitingUpright", 0, True)
    prior = world(actor, tracks, k)
    lookup = actor.names
    world_hip = prior[lookup["Hips"], :3, 3]
    tracks["Hips", "translation"][k] += np.linalg.solve(
        prior[lookup["Armature"], :3, :3], np.array(hip) / scale - world_hip
    )
    tracks["Hips", "rotation"][k] = (
        Rotation.from_euler("x", lean, degrees=True)
        * Rotation.from_quat(tracks["Hips", "rotation"][k])
    ).as_quat()
    tracks["Spine02", "rotation"][k] = (
        Rotation.from_euler("y", 38, degrees=True)
        * Rotation.from_quat(tracks["Spine02", "rotation"][k])
    ).as_quat()
    for side, direction in zip(("Right", "Left"), (near, far)):
        parent = lookup["Hips"]
        for name, child, goal in (
            ("UpLeg", "Leg", direction),
            ("Leg", "Foot", direction if k in (7, 8) else [0, -1, 0.15]),
        ):
            j, c = lookup[side + name], lookup[side + child]
            axis = prior[c, :3, 3] - prior[j, :3, 3]
            aim = align(axis, np.array(goal)) @ prior[j, :3, :3]
            pose = world(actor, tracks, k)
            local = np.linalg.solve(pose[parent, :3, :3], aim)
            tracks[side + name, "rotation"][k] = Rotation.from_matrix(local).as_quat()
            parent = j


def repair(bank, action, actor, tracks):
    if not selected(bank, action):
        return
    info = inputs()[1][bank]["actions"][action]
    n = info["poses"]
    bind, h = rig(actor)
    scale = height(bank) / h
    node = {"LittleJohn": "Staff", "MerryManStaff": "Pole", "Friar Tuck": "Mace"}[bank]
    corrections, targets = [], []
    for k in range(n):
        jumping = bank == "LittleJohn" and action == "ExecutingSword" and 5 <= k <= 9
        if jumping:
            kick(actor, tracks, k, scale)
        if node == "Mace":
            tuck_stance(actor, tracks, action, k)
        pose = world(actor, tracks, k)
        shift = np.zeros((2, 3))
        hands = {}
        if (node, "scale") in tracks and np.any(tracks[node, "scale"][k]):
            origin = tracks[node, "translation"][k]
            axis = Rotation.from_quat(tracks[node, "rotation"][k]).as_matrix()[:, 1]
            views = list(images(bank, action, k))
            if node == "Mace":
                point = silver(views)
                if point is not None:
                    grip, direction = mace_target(
                        actor, pose, views, point, h, scale, axis
                    )
                    cross = tuck_cross(action, k)
                    if cross is not None:
                        direction, left = cross
                        grip = point - direction * (0.185 * height(bank))
                        hands["Left"] = left / scale
                    tracks[node, "rotation"][k] = Rotation.align_vectors(
                        direction, [0.0, 1.0, 0.0]
                    )[0].as_quat()
                    origin[:] = grip / scale
                hands["Right"] = origin.copy()
            else:
                trace = shaft(views, (1.16 if node == "Staff" else 1.10) * height(bank))
                delta = np.zeros(3) if trace is None else trace[0] / scale - origin
                delta *= min(0.8, 0.10 * h / (np.linalg.norm(delta) + 1e-8))
                for side in grasp(bank, action, k, n):
                    wrist = palm(actor, pose, side, h)
                    hands[side] = origin + delta + axis * (axis @ (wrist - origin))
                if hands:
                    origin += delta
                if jumping:
                    if trace is None or abs(axis[1]) < 0.8:
                        raise ValueError(f"Missing upright staff in {action} frame {k}")
                    origin[:] = trace[0] / scale
                    for side, y in (("Right", 56), ("Left", 40)):
                        hands[side] = origin + axis * (
                            (y / scale - origin[1]) / axis[1]
                        )
            for i, side in enumerate(("Right", "Left")):
                if side in hands:
                    shift[i] = (hands[side] - palm(actor, pose, side, h)) * scale
        fields = distances(bank, info["id"], k)
        if len(fields) != len(VIEWS):
            raise ValueError(f"Incomplete silhouette set for {bank}/{action}/{k}")
        corrections.append(fit(actor, tracks, k, fields, scale, shift, True))
        targets.append(hands)
    for k, x in enumerate(
        gaussian_filter1d(np.asarray(corrections), 0.45, axis=0, mode="nearest")
    ):
        apply_pose(actor, tracks, k, x, scale)
        if not targets[k]:
            continue
        pose = world(actor, tracks, k)
        for side, goal in targets[k].items():
            grip_adjustment(actor, tracks, k, side, pose, goal, bind, h)
        updated = world(actor, tracks, k)
        error = [palm(actor, updated, s, h) - g for s, g in targets[k].items()]
        if node == "Mace":
            tracks[node, "translation"][k] = palm(actor, updated, "Right", h)
        else:
            tracks[node, "translation"][k] += np.mean(error, axis=0)
