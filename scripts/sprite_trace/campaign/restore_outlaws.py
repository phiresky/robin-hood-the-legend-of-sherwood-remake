"""Reseat Will's flail and shield and Stuteley's hatchet in the clean hands.

From output/cast, run after restore_body and before restore_outlaws_playback.
Keep each input bank name as the filename in a separate output directory.
"""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from carryfit import subset
from guard_restore_hand import palm_frame, reskin
from guard_restore_ik import arm, corrections, fit, norm, unit
from halberd import prop_scale
from john_restore import layout, relax
from john_restore_playback import balance, read
from repair_cast import append_track, save, validate
from restore_outlaws_trace import LINKS, retrace
from stock_playback import world_matrices

# Calibrated palm size, handle center and five flexion angles for each hand.
GRIPS = {
    ("WillScarlet", "Right"): (
        0.90,
        [-0.131915, -3.866805, 0.95],
        [0.33729, 0.59360, 0.56, 0.98441, -0.73017],
    ),
    ("WillScarlet", "Left"): (
        0.98,
        [0.329753, -4.28170, 0.95],
        [0.50051, 0.44335, 0.98856, 0.59520, -0.81996],
    ),
    ("Stuteley", "Right"): (
        0.88,
        [-0.431334, -4.03658, 1.22],
        [0.60879, 0.61013, 0.56, 0.9498, -0.52238],
    ),
}
WEAPON = {"WillScarlet": "Flail", "Stuteley": "Hatchet"}


def geometry(a, bank, side, grips=GRIPS):
    scale, grasp, _ = grips[bank, side]
    root = a.transforms()[a.names[side + "Hand"]]
    basis = unit(np.linalg.solve(root[:3, :3], palm_frame(side)).T).T
    return basis @ grasp * scale, basis[:, 2]


def rig(a, d, data, px, bank, grips=GRIPS):
    nodes = d["nodes"]
    skin = d["skins"][0]
    inverse = list(a.inv)
    attrs = d["meshes"][0]["primitives"][0]["attributes"]
    joints = a.j.copy()
    weights = a.get(attrs["WEIGHTS_0"]).copy()
    bind = a.transforms()
    hands = {}
    for side in ("Right", "Left"):
        if (bank, side) not in grips:
            continue
        hand = a.names[side + "Hand"]
        wrist = bind[hand, :3, 3]
        frame = palm_frame(side)
        local = np.linalg.solve(bind[hand, :3, :3], frame)
        axis = unit(local[:, 2])
        ids = [a.ids.index(hand)]
        bones = []
        size, grasp, angles = grips[bank, side]
        scale = size / px
        hand_fit = layout(side)
        for i, (x, y, _) in enumerate(hand_fit.pivots):
            angle = angles[i]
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
        hands[side] = (bones, unit(local.T).T @ grasp * size, axis)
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


def attachment(name, side, weapon, w, actor, px):
    """Classify by which hand actually carries the prop through each transition."""
    prop = w[:, actor.names[weapon]]
    valid = norm(prop[:, :3, 1])[:, 0] > 0.01
    wrist = w[:, actor.names[side + "Hand"], :3, 3]
    hold = valid & (norm(wrist - prop[:, :3, 3])[:, 0] * px < 3.15)
    if name.startswith(("BeingLiftedLittleJohn", "BeingDroppedLittleJohn")):
        hold[:] = False
    shield = np.zeros(len(w), bool)
    if side == "Right" and "Shield" in name and weapon == "Flail":
        shield[:] = True
        if name == "RaisingShield":
            shield[0] = False
        if name == "LoweringShield":
            shield[-1] = False
    return hold, shield


def native(a, bank, px, clip, hands):
    times, tr, _ = read(a, clip)
    loop = clip["extras"]["loop"]
    n = len(clip["extras"]["frames"])
    if len(times) != n + 1:
        raise ValueError("Expected native keys")
    name = clip["name"]
    if bank == "WillScarlet":
        retrace(clip, tr, px)
    w = world_matrices(a, tr)[:n]
    weapon = WEAPON[bank]
    for side, (bones, center, axis) in hands.items():
        hold, shield = attachment(name, side, weapon, w, a, px)
        grip = hold | shield
        if not grip.any():
            continue
        # Pad loop boundaries so the wrist solve sees both neighboring poses.
        order = np.tile(np.arange(n), 3 if loop and n > 1 else 1)
        frames = np.flatnonzero(grip[order])
        keys = order[frames]
        nodes, anchors, bases, rest = arm(a, side, w[keys], px)
        prop = w[keys, a.names[weapon]].copy()
        if shield.any():
            use = shield[keys]
            prop[use] = w[keys[use], a.names["Shield"]]
            prop[use, :3, 3] -= prop[use, :3, 2] * (2.2 / px)
        direction = unit(prop[:, :3, 1])
        targets = prop[:, :3, 3] * px
        for seed in (0.5, 0.0, 1.0):
            try:
                pose = fit(
                    anchors, bases, center, axis, targets, direction, rest, frames, seed
                )
                break
            except ValueError as exc:
                if str(exc) != "Could not solve wrist contact":
                    raise
        else:
            raise ValueError(f"{side}: no reachable grip")
        pose = relax(
            anchors, bases, center, axis, targets, direction, rest, frames, pose
        )
        mid = (
            (frames >= n) & (frames < 2 * n)
            if len(order) > n
            else np.ones(len(keys), bool)
        )
        for node, delta in corrections(nodes, bases, pose):
            key = a.nodes[node].name, "rotation"
            q = tr[key][:n].copy()
            q[grip] = (
                Rotation.from_quat(q[grip]) * Rotation.from_rotvec(delta[mid])
            ).as_quat()
            tr[key] = validate(np.vstack([q, q[-1]]), "rotation", n, loop)
        for node, bend in bones:
            q = Rotation.from_rotvec(grip[:, None] * bend).as_quat()
            tr[node, "rotation"] = validate(np.vstack([q, q[-1]]), "rotation", n, loop)
    for side in ("Right", "Left"):
        balance(a, tr, side, loop)
    return tr


def build(path, output):
    bank = path.stem
    if path.resolve() == output.resolve() or bank not in WEAPON:
        raise ValueError("Specify a separate destination and a known source")
    a, d = subset(path, ())
    px = prop_scale(a, bank)
    data = bytearray(a.data)
    hands = rig(a, d, data, px, bank)
    for clip in d["animations"]:
        try:
            tr = native(a, bank, px, clip, hands)
        except ValueError as ex:
            raise ValueError(clip["name"]) from ex
        for (node, kind), v in tr.items():
            if (
                isinstance(node, str)
                and node not in ("Flail", *LINKS)
                and not node.endswith(("Shoulder", "Arm", "Hand"))
            ):
                continue
            index = a.names[node] if isinstance(node, str) else node
            append_track(d, data, clip, (index, kind), v)
    save(output, d, data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("output", type=Path)
    build(**vars(parser.parse_args()))
