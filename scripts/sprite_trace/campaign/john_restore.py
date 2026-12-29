"""Fit Little John's restored hands to the existing animated staff."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from carryfit import subset
from guard_restore_hand import Layout, palm_frame, reskin
from guard_restore_ik import arm, corrections, exp, fit, log, transpose, unit
from halberd import prop_scale
from repair_cast import append_track, save, validate
from stock_playback import world_matrices


def layout(side):
    """Three finger joints and an opposing thumb calibrated to the staff radius."""
    points = ((-1.42, -3.85), (-1.6, -4.65), (-1.4, -5.7), (-0.38, -2.9), (0.4, -4.5))
    grasp, angles = (
        ((0.29146, -3.82529, 1.4), (0.38459, 0.30195, 0.64, 0.92822, -0.4594))
        if side == "Right"
        else ((0.16867, -4.04737, 1.4), (0.42465, 0.25404, 0.59763, 0.95205, -0.46903))
    )
    pivots = tuple((*pt, angle) for pt, angle in zip(points, angles, strict=True))
    return Layout(
        pivots, (3.8, 5.35, 6.35, 2.7, 3.8), (1.8, 1.1, 1.15, 1.8, 1.3), grasp
    )


def rig(a, d, data, px):
    nodes = d["nodes"]
    skin = d["skins"][0]
    inverse = list(a.inv)
    attrs = d["meshes"][0]["primitives"][0]["attributes"]
    joints = a.j.copy()
    weights = a.get(attrs["WEIGHTS_0"]).copy()
    bind = a.transforms()
    hands = {}
    for side in ("Right", "Left"):
        hand = a.names[side + "Hand"]
        wrist = bind[hand, :3, 3]
        frame = palm_frame(side)
        local = np.linalg.solve(bind[hand, :3, :3], frame)
        axis = unit(local[:, 2])
        ids = [a.ids.index(hand)]
        bones = []
        scale = 1.22 / px
        hand_fit = layout(side)
        for i, (x, y, angle) in enumerate(hand_fit.pivots):
            if i in (0, 3):
                parent = hand
                previous = wrist
            pivot = wrist + frame @ np.array([x, y, 0]) * scale
            offset = np.linalg.solve(bind[hand, :3, :3], pivot - previous)
            name = side + ("Curl" + str(i + 1) if i < 3 else "CurlThumb" + str(i - 2))
            if name in a.names:
                raise ValueError("Hand is already rigged")
            node = len(nodes)
            nodes.append({"name": name, "translation": offset.tolist()})
            nodes[parent].setdefault("children", []).append(node)
            skin["joints"].append(node)
            ids.append(len(inverse))
            matrix = bind[hand].copy()
            matrix[:3, 3] = pivot
            inverse.append(np.linalg.inv(matrix))
            bones.append((node, angle * axis * (1 if side == "Right" else -1)))
            parent, previous = node, pivot
        reskin(a, joints, weights, hand_fit, (a.v - wrist) @ frame / scale, ids)
        hands[side] = (bones, unit(local.T).T @ hand_fit.grasp * 1.22, axis)
    for index, array in [
        (attrs["JOINTS_0"], joints),
        (attrs["WEIGHTS_0"], weights),
        (skin["inverseBindMatrices"], np.array(inverse, "<f4").transpose(0, 2, 1)),
    ]:
        acc = d["accessors"][index]
        if acc.get("byteOffset", 0) or array.dtype != a.get(index).dtype:
            raise ValueError("Unexpected skin layout")
        d["bufferViews"][acc["bufferView"]] = {
            "buffer": 0,
            "byteOffset": len(data),
            "byteLength": array.nbytes,
        }
        data.extend(array.tobytes())
        acc["count"] = len(array)
    return hands


def grip(name, side, n):
    t = np.arange(n)
    if name.startswith(
        (
            "Striking",
            "Parrying",
            "WalkingBackwardsSword",
            "Strafing",
            "TransitionWaitingSwordParryingSword",
            "TransitionParryingSwordWaitingSword",
        )
    ) or name in (
        "WaitingSword",
        "WalkingSword",
        "ExecutingSword",
        "BeingWeakSword",
        "BeingHitSword",
        "BeingStunnedSword",
        "HittingTarget",
    ):
        return np.ones(n, bool)
    if name in ("TransitionRaisingSword", "TransitionLoweringSword"):
        if name == "TransitionLoweringSword":
            t = t[::-1]
        return t >= (1 if side == "Right" else n - 1)
    if name == "StandingUpSword":
        return t >= 4
    if name in ("ExtractingArrowSword", "Provoking", "UsingLever") and side == "Right":
        return np.ones(n, bool)
    return np.zeros(n, bool)


def relax(anchors, bases, center, axis, targets, direction, rest, frames, pose):
    """Reduce sharp turns in local joint space while keeping both grip constraints."""
    if len(pose) < 2:
        return pose
    for _ in range(5):
        local = pose.copy()
        local[:, 0] = transpose(bases[:, 0]) @ pose[:, 0]
        local[:, 1:] = transpose(pose[:, :-1]) @ pose[:, 1:]
        turns = log(transpose(local[:-1]) @ local[1:])
        turns *= np.clip(
            (np.linalg.norm(turns, axis=2, keepdims=True) - 0.65) / 0.8, 0, 1
        )
        if not turns.any():
            break
        delta = np.zeros_like(local[..., 0])
        delta[:-1] += turns
        delta[1:] -= turns
        local = local @ exp(0.12 * delta)
        trial = local.copy()
        trial[:, 0] = bases[:, 0] @ local[:, 0]
        for j in range(1, 4):
            trial[:, j] = trial[:, j - 1] @ local[:, j]
        # Use the same bone lengths and local offsets after smoothing.
        joints = anchors.copy()
        segments = transpose(bases[:, :-1]) @ np.diff(anchors, axis=1)[..., None]
        joints[:, 1:] = joints[:, :1] + np.cumsum(
            (trial[:, :-1] @ segments)[..., 0], axis=1
        )
        try:
            pose = fit(
                joints,
                trial,
                center,
                axis,
                targets,
                direction,
                rest,
                frames,
                lock_only=True,
            )
        except ValueError as exc:
            if str(exc) != "Could not solve wrist contact":
                raise
            # Keep the last grip that met both constraints.
            break
    return pose


def reorient(shaft, right, left, both):
    """Treat the symmetric ends as interchangeable, keeping right above left."""
    crossed = ((right - left) * shaft[:, :3, 1]).sum(1) < 0
    return crossed & both


def adjust(a, d, data, clip, px, hands):
    n = len(clip["extras"]["frames"])
    loop = clip["extras"]["loop"]
    name = clip["name"]
    if not grip(name, "Right", n).any():
        return
    tr = {
        (a.nodes[c["target"]["node"]].name, c["target"]["path"]): a.get(
            clip["samplers"][c["sampler"]]["output"]
        )
        for c in clip["channels"]
    }
    w = world_matrices(a, tr)

    def write(node, q):
        append_track(
            d,
            data,
            clip,
            (node, "rotation"),
            validate(np.vstack([q, q[-1]]), "rotation", n, loop),
        )

    staff = a.names["Staff"]
    # A line trace cannot distinguish the ends. A swapped key sends the two
    # fists through each other between adjacent poses even with exact endpoint IK.
    reverse = reorient(
        w[:n, staff],
        w[:n, a.names["RightHand"], :3, 3],
        w[:n, a.names["LeftHand"], :3, 3],
        grip(name, "Left", n),
    )
    if reverse.any():
        q = tr["Staff", "rotation"][:n].copy()
        q[reverse] = (
            Rotation.from_quat(q[reverse]) * Rotation.from_rotvec([np.pi, 0, 0])
        ).as_quat()
        write(staff, q)
        w[np.flatnonzero(reverse), staff, :3, 1:3] *= -1
    for side, (bones, center, axis) in hands.items():
        active = grip(name, side, n)
        if not active.any():
            continue
        order = np.tile(np.arange(n), 3 if loop else 1)
        frames = np.flatnonzero(active[order])
        keys = order[frames]
        nodes, anchors, bases, rest = arm(a, side, w[keys], px)
        shaft = w[keys, a.names["Staff"]]
        direction = unit(shaft[:, :3, 1])
        origin = shaft[:, :3, 3] * px
        station = ((anchors[:, 3] - origin) * direction).sum(1)
        # John picks the fallen staff up underhand, then rolls into his guard.
        # Keep the thumb on the reachable side until he is standing.
        if name == "StandingUpSword":
            direction[reverse[keys]] *= -1
            station[reverse[keys]] *= -1
        targets = origin + station[:, None] * direction
        try:
            pose = fit(
                anchors, bases, center, axis, targets, direction, rest, frames, 0.55
            )
        except ValueError as ex:
            raise ValueError((side, name)) from ex
        pose = relax(
            anchors, bases, center, axis, targets, direction, rest, frames, pose
        )
        middle = (frames >= n) & (frames < 2 * n) if loop else np.ones(len(keys), bool)
        for node, delta in corrections(nodes, bases, pose):
            q = tr[a.nodes[node].name, "rotation"][:n].copy()
            q[active] = (
                Rotation.from_quat(q[active]) * Rotation.from_rotvec(delta[middle])
            ).as_quat()
            write(node, q)
        for node, bend in bones:
            write(node, Rotation.from_rotvec(active[:, None] * bend).as_quat())


def build(path, output):
    if path.resolve() == output.resolve():
        raise ValueError("Specify separate output")
    a, d = subset(path, ())
    if "Staff" not in a.names:
        raise ValueError("Missing animated staff")
    px = prop_scale(a, "LittleJohn")
    data = bytearray(a.data)
    hands = rig(a, d, data, px)
    for clip in d["animations"]:
        adjust(a, d, data, clip, px, hands)
    save(output, d, data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("output", type=Path)
    build(**vars(parser.parse_args()))
