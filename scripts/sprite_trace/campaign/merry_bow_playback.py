"""Preserve MerryManBow's grip and string contacts between native keys."""

import argparse
from pathlib import Path

import numpy as np
from carryfit import subset
from guard_restore_ik import arm, corrections, norm, turn, unit
from guard_restore_playback import insert, write_tracks
from halberd import prop_scale
from john_restore_playback import align, read, sample
from merry_bow_restore import BANK, GRIPS, HEIGHT
from repair_cast import save
from restore_outlaws import geometry
from scipy.spatial.transform import Rotation
from stock_playback import world_matrices

SIDES = ("Left", "Right")
LINES = ("Upper string", "Lower string")


def palms(a, w, px, hands):
    return np.stack(
        [
            w[:, a.names[side + "Hand"], :3, 3] * px
            + unit(w[:, a.names[side + "Hand"], :3, :3].transpose(0, 2, 1)).transpose(
                0, 2, 1
            )
            @ hands[side][0]
            for side in SIDES
        ],
        axis=1,
    )


def dot(x, y):
    return (x * y).sum(-1, keepdims=True)


def dimensions(px):
    return 0.356 * HEIGHT * px, 0.129 * HEIGHT * px


def position(palm, b, px):
    return dot(palm - b[:, :3, 3] * px, b[:, :3, 1])


def rest(b, y, px):
    half, depth = dimensions(px)
    return y * b[:, :3, 1] - depth * (y / half) ** 2 * b[:, :3, 2]


def wrist(a, w, px, hands, side, target, active, middle):
    if not active.any():
        return
    center, axis = hands[side]
    nodes, x, m, _ = arm(a, side, w[active], px)
    pose = align(x, m, center, axis, target[active], m[:, 3] @ axis)
    for node, delta in corrections(nodes, m, pose):
        key = a.nodes[node].name, "rotation"
        middle[key][active] = (
            Rotation.from_quat(middle[key][active]) * Rotation.from_rotvec(delta)
        ).as_quat()


def repair(a, px, hands, original_times, times, tr, mode, name, iteration):
    middle = sample(tr, mode)
    w = world_matrices(a, middle)
    b = w[:, a.names["Bow"]]
    bw = world_matrices(a, tr)
    bow = bw[:, a.names["Bow"]]
    enabled = norm(bow[:, :3, 1])[:, 0] > 0.999
    active = enabled[:-1] & enabled[1:]
    points = palms(a, w, px, hands)
    ends = palms(a, bw, px, hands)
    selected = np.zeros(len(w), bool)

    def held(side):
        key = side + "Curl1", "rotation"
        if key not in tr:
            return np.zeros(len(w), bool)
        grip = Rotation.from_quat(tr[key]).magnitude() > GRIPS[BANK, side][2][0] * 0.999
        return active & grip[:-1] & grip[1:]

    shaft = bw[:, a.names["Arrow"]]
    visible = norm(shaft[:, :3, 1])[:, 0] > 0.01
    left = held("Left")
    both = left & held("Right") & ~visible[:-1] & ~visible[1:]
    stations = []
    for j in range(2):
        station = position(ends[:, j], bow, px)
        stations.append((station[:-1] + station[1:]) * 0.5)
    switch = (
        both
        & ((stations[0] - stations[1])[:, 0] < 6)
        & ((stations[0] - stations[1])[:, 0] > -6)
    )
    # Lead the released hand around the other wrist while the bow turns over.
    if name == "Provoking" and iteration == 0:
        wrist(a, w, px, hands, "Right", points[:, 1] + [-4, 0, 0], switch, middle)
    # Opposite grip stations cross in a few sweeps. Open the right hand
    # instead of sliding two closed fists through each other.
    if switch.any():
        for key in middle:
            if key[0].startswith("RightCurl"):
                middle[key][switch] = [0, 0, 0, 1]
        both &= ~switch
        selected |= switch
    # Carry the bow at the interpolated wrist. For a strike, share the
    # deviation between the two hands and solve both palms onto the stave.
    origins = np.stack(
        [points[:, j] - rest(b, stations[j], px) for j in range(2)], axis=1
    )
    center = b[:, :3, 3] * px
    origin = center.copy()
    origin[left] = origins[left, 0]
    origin[both] = origins[both].mean(1)
    selected |= norm(origin - center)[:, 0] > 0.075
    if both.any():
        for j, side in enumerate(SIDES):
            shift = origin - origins[:, j]
            move = both & (norm(shift)[:, 0] > 0.075)
            selected |= move
            wrist(a, w, px, hands, side, points[:, j] + shift, move, middle)
    middle["Bow", "translation"][:] = origin / px
    half, depth = dimensions(px)
    brace = origin - depth * b[:, :3, 2]
    nock = brace.copy()
    if visible.any():
        phase = np.interp(
            (times[1:] + times[:-1]) * 0.5,
            original_times,
            np.arange(len(original_times)),
        )
        attached = active & visible[:-1] & visible[1:]
        if name.startswith("Shooting"):
            attached &= phase < 1
        arrow = middle["Arrow", "translation"]
        selected |= attached & (norm(arrow * px - points[:, 1])[:, 0] > 0.075)
        arrow[attached] = points[attached, 1] / px
        amount = np.ones(len(w))
        if name == "TransitionLoadingBow":
            amount = np.clip(phase - 3, 0, 1)
        if name == "TransitionUnloadBow":
            amount = np.clip(1 - phase, 0, 1)
        nock[attached] += (points[attached, 1] - brace[attached]) * amount[
            attached, None
        ]
        if name.startswith("Shooting"):
            loose = (phase > 1) & (phase < 2)
            pull = original_times[1]
            start = tr["Arrow", "translation"][np.searchsorted(times, pull)] * px
            # Keep the moving shaft tangent to the arrow rest as the nock
            # accelerates past the brace. At half time the string is free.
            seat = origin + b[:, :3, :3] @ [-0.82, 2.52, 0]
            line = unit(seat - start)
            advance = np.clip(phase[:, None] - 1, 0, 1) * 32
            position_px = start + advance * line
            nock[loose] = position_px[loose] + (
                brace[loose] - position_px[loose]
            ) * np.clip((phase[loose, None] - 1.5) * 7.5, 0, 1)
            arrow[loose] = position_px[loose] / px
            rot = Rotation.from_rotvec(turn(unit(w[:, a.names["Arrow"], :3, 1]), line))
            key = "Arrow", "rotation"
            middle[key][loose] = (rot * Rotation.from_quat(middle[key])).as_quat()[
                loose
            ]
            if iteration < 4:
                selected |= loose
    # A rotation of each string half alone leaves an opening between them.
    # Rebuild their common endpoint while preserving roll around the line.
    for sign, line in zip((1, -1), LINES, strict=True):
        prev = w[:, a.names[line]]
        tip = brace + sign * half * b[:, :3, 1]
        miss = norm(prev[:, :3, 3] * px - tip)
        gap = norm((prev[:, :3, 3] + HEIGHT * prev[:, :3, 1]) * px - nock)
        selected |= active & (np.maximum(miss, gap)[:, 0] > 0.065)
        key = line, "rotation"
        delta = nock - tip
        R = Rotation.from_rotvec(turn(unit(prev[:, :3, 1]), unit(delta)))
        middle[key][active] = (R * Rotation.from_quat(middle[key])).as_quat()[active]
        middle[line, "translation"][active] = tip[active] / px
        middle[line, "scale"][active, 1] = norm(delta)[active, 0] / px / HEIGHT
    return selected, middle


def build(src, dst):
    if src.resolve() == dst.resolve():
        raise ValueError("Use a separate output")
    a, d = subset(src, ())
    if (
        not {"LeftCurlThumb2", "RightCurlThumb2", "Bow", "Arrow", "Quiver", *LINES}
        <= a.names.keys()
    ):
        raise ValueError("Run merry_bow_restore on the native MerryManBow first")
    px = prop_scale(a, BANK)
    hands = {side: geometry(a, BANK, side, GRIPS) for side in SIDES}
    data = bytearray(a.data)
    for c in d["animations"]:
        base, original, mode = read(a, c)
        if len(base) != len(c["extras"]["frames"]) + 1:
            raise ValueError("Expected native keys")
        if ("Bow", "translation") not in original or len(base) <= 2:
            continue
        times, tr = base, original
        for iteration in range(6):
            mask, middle = repair(
                a, px, hands, base, times, tr, mode, c["name"], iteration
            )
            if not mask.any():
                break
            times = insert(times, (times[1:] + times[:-1]) * 0.5, mask)
            tr = {k: insert(v, middle[k], mask) for k, v in tr.items()}
        write_tracks(a, d, data, c, base, original, times, tr)
    save(dst, d, data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
