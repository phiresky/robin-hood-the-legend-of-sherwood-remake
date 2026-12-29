"""Reseat Merry Men weapons on clean, individually calibrated hands."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from carryfit import subset
from guard_restore_ik import arm, corrections, fit, norm, unit
from halberd import prop_scale
from john_restore_playback import balance, read
from repair_cast import append_track, save, validate
from restore_outlaws import rig
from stock_playback import world_matrices

GRIPS = {
    ("MerryManA", "Right"): (
        1.0,
        [0.30014, -3.67884, 1.0],
        [0.55923, 0.37440, 0.54142, 0.71816, -0.52209],
    ),
    ("MerryManA", "Left"): (
        1.11,
        [-0.0179, -3.57135, 1.0],
        [0.62524, 0.54829, 0.56, 0.63, -0.52],
    ),
    ("MerryManB", "Right"): (
        1.4,
        [0.54218, -3.92158, 0.45],
        [0.81210, 0.79931, 0.57480, 0.41439, -0.47868],
    ),
    ("MerryManB", "Left"): (
        1.4,
        [0.43790, -4.11758, 0.45],
        [0.80074, 0.84357, 0.54080, 0.39424, -0.47693],
    ),
    ("MerryManC", "Right"): (
        1.9,
        [0.66772, -3.96360, 0.5],
        [0.80652, 0.76814, 0.76624, 0.78952, -0.55709],
    ),
    ("MerryManStaff", "Right"): (
        0.90,
        [0.78571, -4.14339, 1.0],
        [0.91618, 0.84818, 0.52147, 0.61230, -0.50713],
    ),
    ("MerryManStaff", "Left"): (
        0.90,
        [0.73141, -4.30889, 1.0],
        [0.88405, 0.84430, 0.53890, 0.62851, -0.51999],
    ),
}
GEAR = {
    "MerryManA": {"Right": ["Sword"], "Left": ["Shield", "Bow"]},
    "MerryManB": {"Right": ["Pole"], "Left": ["Pole"]},
    "MerryManC": {"Right": ["Club"]},
    "MerryManStaff": {"Right": ["Pole"], "Left": ["Pole"]},
}


def targets(a, bank, side, w, px):
    wrist = w[:, a.names[side + "Hand"], :3, 3] * px
    result = np.zeros_like(wrist)
    direction = result.copy()
    role = np.full(len(w), "", dtype="<U8")
    for prop in GEAR[bank][side]:
        m = w[:, a.names[prop]]
        valid = norm(m[:, :3, 1])[:, 0] > 0.01
        axis = unit(m[:, :3, 1])
        center = m[:, :3, 3] * px
        if prop == "Pole":
            along = ((wrist - center) * axis).sum(1)
            if side == "Left":
                right = w[:, a.names["RightHand"], :3, 3] * px
                radial = right - center
                station = (radial * axis).sum(1)
                other = norm(radial - station[:, None] * axis)[:, 0] < 4.3
                valid &= ~other | ((station - along) > 5.5)
            center += (
                axis
                * np.clip(
                    along,
                    -26 if bank == "MerryManStaff" else -16,
                    26 if bank == "MerryManStaff" else 19,
                )[:, None]
            )
        elif prop == "Shield":
            center -= 1.9 * m[:, :3, 2]
        valid &= norm(wrist - center)[:, 0] < (
            {"Club": 7.0, "Sword": 6.0, "Pole": 4.3}.get(prop, 5.0)
        )
        role[valid] = prop
        result[valid] = center[valid]
        direction[valid] = axis[valid]
    return role, result, direction


def solve(anchors, bases, center, axis, target, direction, rest, frames):
    for seed in (0.5, 0.0, 1.0):
        try:
            return fit(
                anchors, bases, center, axis, target, direction, rest, frames, seed
            )
        except ValueError as ex:
            if str(ex) != "Could not solve wrist contact":
                raise
    if len(anchors) < 2:
        raise ValueError(f"No contact: {frames[0]}")
    parts = []
    for cut in np.array_split(np.arange(len(anchors)), 2):
        parts.append(
            solve(
                anchors[cut],
                bases[cut],
                center,
                axis,
                target[cut],
                direction[cut],
                rest,
                frames[cut],
            )
        )
    return np.concatenate(parts)


def fit_side(a, bank, side, px, hands, world, traces, span):
    bones, center, axis = hands[side]
    roles, target, direction = targets(a, bank, side, world, px)
    active = roles != ""
    frames = np.flatnonzero(active)
    nodes, anchors, bases, rest = arm(a, side, world[active], px)
    # Break the solver's velocity coupling at independent animation boundaries.
    borders = np.array([ids[0] for ids, _ in span])
    clock = frames + np.searchsorted(borders, frames, side="right")
    poses = solve(
        anchors, bases, center, axis, target[active], direction[active], rest, clock
    )
    for node, delta in corrections(nodes, bases, poses):
        key = (a.nodes[node].name, "rotation")
        q = np.zeros((len(world), 3))
        q[active] = delta
        for tr, (indices, loop) in zip(traces, span, strict=True):
            if not active[indices].any():
                continue
            corrected = (
                Rotation.from_quat(tr[key]) * Rotation.from_rotvec(q[indices])
            ).as_quat()
            tr[key] = validate(corrected, "rotation", len(indices) - 1, loop)
    for node, bend in bones:
        for tr, (indices, loop) in zip(traces, span, strict=True):
            if active[indices].any():
                curl = Rotation.from_rotvec(active[indices, None] * bend).as_quat()
                tr[node, "rotation"] = validate(
                    curl, "rotation", len(indices) - 1, loop
                )


def build(path, output):
    bank = path.stem
    if path.resolve() == output.resolve() or bank not in GEAR:
        raise ValueError("Use separate output for a Merry Man")
    a, d = subset(path, ())
    px = prop_scale(a, bank)
    data = bytearray(a.data)
    hands = rig(a, d, data, px, bank, GRIPS)
    traces = []
    world = []
    span = []
    base = 0
    for clip in d["animations"]:
        t, tr, _ = read(a, clip)
        if len(t) != len(clip["extras"]["frames"]) + 1:
            raise ValueError("Expected native keys")
        if bank == "MerryManStaff":
            # The staff is symmetric. Keep the two hand stations in order
            # when a trace swaps its ends during a round strike.
            w = world_matrices(a, tr)
            m = w[:, a.names["Pole"]]
            delta = w[:, a.names["RightHand"], :3, 3] - w[:, a.names["LeftHand"], :3, 3]
            reverse = (delta * m[:, :3, 1]).sum(1) < 0
            reverse &= targets(a, bank, "Right", w, px)[0] == "Pole"
            if reverse.any():
                q = tr["Pole", "rotation"].copy()
                q[reverse] = (
                    Rotation.from_quat(q[reverse]) * Rotation.from_rotvec([np.pi, 0, 0])
                ).as_quat()
                tr["Pole", "rotation"] = validate(
                    q, "rotation", len(q) - 1, clip["extras"]["loop"]
                )
        traces.append(tr)
        world.append(world_matrices(a, tr))
        span.append((np.arange(len(t)) + base, clip["extras"]["loop"]))
        base += len(t)
    world = np.concatenate(world)
    for side in hands:
        fit_side(a, bank, side, px, hands, world, traces, span)
    for clip, tr in zip(d["animations"], traces, strict=True):
        for side in ("Right", "Left"):
            balance(a, tr, side, clip["extras"]["loop"])
        for (node, kind), v in tr.items():
            if isinstance(node, str) and not node.endswith(
                ("Shoulder", "Arm", "Hand", "Pole")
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
