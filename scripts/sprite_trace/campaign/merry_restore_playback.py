"""Refine Merry Men grip contacts between unchanged sprite timestamps."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from carryfit import subset
from cast_export import game_keys
from guard_restore_ik import arm, corrections, norm, turn, unit
from guard_restore_playback import insert
from halberd import prop_scale
from john_restore_playback import align, read, sample
from merry_restore import GEAR, GRIPS, solve
from repair_cast import append_track, save
from restore_outlaws import geometry
from stock_playback import world_matrices


def grip(a, px, w, bank, side):
    wrist = w[:, a.names[side + "Hand"]]
    basis = unit(wrist[:, :3, :3].transpose(0, 2, 1)).transpose(0, 2, 1)
    center, axis = geometry(a, bank, side, GRIPS)
    return wrist[:, :3, 3] * px + basis @ center, basis @ axis


def attachment(m, prop, px, point):
    center = m[:, :3, 3] * px
    axis = unit(m[:, :3, 1])
    if prop == "Shield":
        center -= 1.9 * m[:, :3, 2]
    elif prop == "Pole":
        center += axis * ((point - center) * axis).sum(1, keepdims=True)
    return center, axis


def roles(a, px, w, bank, tr):
    result = {}
    for side, props in GEAR[bank].items():
        key = side + "Curl1", "rotation"
        if key not in tr:
            continue
        held = Rotation.from_quat(tr[key]).magnitude() > 0.999 * GRIPS[bank, side][2][0]
        point, _ = grip(a, px, w, bank, side)
        for prop in props:
            center, _ = attachment(w[:, a.names[prop]], prop, px, point)
            active = held & (norm(point - center)[:, 0] < 0.025)
            if active.any():
                result[prop, side] = active
                held &= ~active
        if held.any():
            raise ValueError(f"Grip out of range {side} {np.flatnonzero(held)}")
    return result


def shaft_path(centers, axes, masks, origin, weight=1.0):
    """Average two hand directions and their connecting line. Keep longitudinal slip."""
    count = masks.sum(1, keepdims=True)
    mean = (centers * masks[:, :, None]).sum(1) / np.maximum(1, count)
    line = unit(centers[:, 0] - centers[:, 1])
    direction = unit((axes * masks[:, :, None]).sum(1) + weight * line * (count == 2))
    radial = mean - origin
    return direction, radial - direction * (direction * radial).sum(1, keepdims=True)


def refine(a, bank, px, clip):
    times, tr, inter = read(a, clip)
    if len(times) != len(clip["extras"]["frames"]) + 1:
        raise ValueError("Expected native keys")
    contacts = roles(a, px, world_matrices(a, tr), bank, tr)
    if not contacts:
        return times, tr
    for iteration in range(10):
        middle = sample(tr, inter)
        w = world_matrices(a, middle)
        selected = np.zeros(len(w), bool)
        active = {k: v[1:] & v[:-1] for k, v in contacts.items()}
        if "Pole" in a.names:
            sides = ["Right", "Left"]
            masks = np.stack(
                [active.get(("Pole", side), selected) for side in sides], axis=1
            )
            points, axes = [
                np.stack(arrays, axis=1)
                for arrays in zip(
                    *(grip(a, px, w, bank, s) for s in sides), strict=True
                )
            ]
            shaft = w[:, a.names["Pole"]]
            # During the extended execution swing, lead with the connecting
            # line to keep the staff within both arms’ reach.
            weight = (
                10.0
                if bank == "MerryManStaff" and clip["name"] == "ExecutingSword"
                else 1.0
            )
            direction, shift = shaft_path(
                points, axes, masks, shaft[:, :3, 3] * px, weight
            )
            # Lead the sweep over the shoulder when the palms turn almost 180 degrees apart.
            if (
                bank == "MerryManStaff"
                and clip["name"] == "StrikingSemiroundRightSword"
                and iteration == 0
            ):
                direction[2] = [0.0, 1.0, 0.0]
                radial = points[2].mean(0) - shaft[2, :3, 3] * px
                shift[2] = radial - direction[2] * np.dot(direction[2], radial)
            spin = turn(unit(shaft[:, :3, 1]), direction)
            move = masks.any(1) & (
                (norm(shift)[:, 0] > 0.075) | (norm(spin)[:, 0] > 0.015)
            )
            if move.any():
                q = middle["Pole", "rotation"]
                q[move] = (
                    Rotation.from_rotvec(spin[move]) * Rotation.from_quat(q[move])
                ).as_quat()
                middle["Pole", "translation"][move] += shift[move] / px
                selected |= move
                w = world_matrices(a, middle)
        for (prop, side), held in active.items():
            if not held.any():
                continue
            point, axis = grip(a, px, w, bank, side)
            target, direction = attachment(w[:, a.names[prop]], prop, px, point)
            spin = turn(direction, axis)
            needs = held & (
                (norm(point - target)[:, 0] > 0.095) | (norm(spin)[:, 0] > 0.018)
            )
            if not needs.any():
                continue
            selected |= needs
            if prop in ("Club", "Sword", "Shield"):
                q = middle[prop, "rotation"]
                q[needs] = (
                    Rotation.from_rotvec(spin[needs]) * Rotation.from_quat(q[needs])
                ).as_quat()
                if prop == "Shield":
                    point += Rotation.from_quat(q).as_matrix()[:, :, 2] * 1.9
                middle[prop, "translation"][needs] = point[needs] / px
            else:
                nodes, anchors, bases, rest = arm(a, side, w[needs], px)
                center, tangent = geometry(a, bank, side, GRIPS)
                try:
                    pose = align(
                        anchors, bases, center, tangent, target[needs], direction[needs]
                    )
                except ValueError:
                    # At full extension a linearized midpoint can sit beyond reach.
                    # Re-seed from the neutral elbow plane for a wider correction.
                    pose = solve(
                        anchors,
                        bases,
                        center,
                        tangent,
                        target[needs],
                        direction[needs],
                        rest,
                        np.flatnonzero(needs),
                    )
                for node, delta in corrections(nodes, bases, pose):
                    q = middle[a.nodes[node].name, "rotation"]
                    q[needs] = (
                        Rotation.from_quat(q[needs]) * Rotation.from_rotvec(delta)
                    ).as_quat()
        if not selected.any():
            return times, tr
        times = insert(times, (times[1:] + times[:-1]) * 0.5, selected)
        tr = {k: insert(v, middle[k], selected) for k, v in tr.items()}
        contacts = {k: insert(v, active[k], selected) for k, v in contacts.items()}
    raise ValueError("Failed to converge")


def build(path, output):
    bank = path.stem
    if path.resolve() == output.resolve() or bank not in GEAR:
        raise ValueError("Specify separate output for a known bank")
    a, d = subset(path, ())
    if "RightCurlThumb1" not in a.names:
        raise ValueError("Run merry_restore first")
    px = prop_scale(a, bank)
    data = bytearray(a.data)
    total = 0
    for clip in d["animations"]:
        try:
            times, tr = refine(a, bank, px, clip)
        except ValueError as ex:
            raise ValueError(clip["name"]) from ex
        ids = game_keys(clip["extras"], times)
        if len(ids) == len(times):
            continue
        total += len(times) - len(ids)
        index = len(d["accessors"])
        d["accessors"].append(
            {
                "bufferView": len(d["bufferViews"]),
                "componentType": 5126,
                "count": len(times),
                "type": "SCALAR",
                "min": [float(times[0])],
                "max": [float(times[-1])],
            }
        )
        d["bufferViews"].append(
            {"buffer": 0, "byteOffset": len(data), "byteLength": times.nbytes}
        )
        data.extend(times.tobytes())
        for s in clip["samplers"]:
            s["input"] = index
        for (name, kind), v in tr.items():
            append_track(d, data, clip, (a.names[name], kind), v)
    save(output, d, data)
    return total


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("output", type=Path)
    print(build(**vars(parser.parse_args())))
