"""Fit MerryManBow's hands to the carry, two-handed melee and draw tracks.

Run from output/cast on the native-key model after body restoration. Keep
the clean source and write to a new MerryManBow.glb before foot correction.
"""

import argparse
from pathlib import Path

import numpy as np
from archer_restore_reach import reach
from archer_restore_wood import arrow, bow, cord
from carryfit import subset
from guard_restore_ik import arm, corrections, norm, unit
from halberd import prop_scale
from john_restore_playback import align, balance, read
from merry_restore import solve
from reconstruct_bow import _attribute, _axes
from repair_cast import append_track, save, validate
from restore_outlaws import rig
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation
from stock_playback import world_matrices
from town_restore_gear import quiver, scale_length
from trimesh import Trimesh

BANK = "MerryManBow"
HEIGHT = 1.71
# Palm scale, handle center and five bends fitted to the restored hand surfaces.
GRIPS = {
    (BANK, "Left"): (0.92, [0.82, -4.24, 0.79], [1.05833, 0.54, 0.18, 0.51480, -1.06]),
    (BANK, "Right"): (0.92, [0.98, -4.24, 0.79], [0.91463, 0.54, 0.18, 0.54438, -1.06]),
}


def field_bow():
    """Broader outer limbs for the short bow, tapering into horn nocks."""
    v, _, c, f = bow()
    # Resize along the local cross sections so the arc, grip, and string
    # loops stay in place. The two cap centers do not belong to rings.
    rings = v[:-2].reshape(-1, 16, 3)
    centers = rings.mean(axis=1, keepdims=True)
    station = np.abs(centers[:, :, 1:2])
    blend = np.clip((station - 0.26) / 0.30, 0, 1)
    target = blend * blend * (3 - 2 * blend)
    rings += (rings - centers) * target * np.array([1.13, 0.77, 0.77])
    return v, Trimesh(v, f, process=False).vertex_normals, c, f


# Fit against the unoccupied part of each 16-view sprite silhouette.
# Constrain tilt and translation to keep the sling on the shoulder.
QUIVER_ROTATION = Rotation.from_rotvec([-0.1812, 0, -0.0988]).as_matrix()
QUIVER_OFFSET = np.array([0.05, 0.016, -0.0083])
QUIVER_SCALE = HEIGHT / 1.79 * np.array([1.0, 0.85, 1.0])


def fitted_quiver():
    """Tilt the sling into the gap between the shoulder and the hood."""
    v, n, c, f = quiver()
    v = (v * QUIVER_SCALE) @ QUIVER_ROTATION.T + QUIVER_OFFSET
    n = (n / QUIVER_SCALE) @ QUIVER_ROTATION.T
    return v, unit(n), c, f


def draw_from_quiver(a, tr, px, hand, key):
    # The outermost nock is within reach as the wrist passes the hood.
    bones, center, axis = hand
    w = world_matrices(a, tr)[key : key + 1]
    nodes, x, m, _ = arm(a, "Right", w, px)
    q = w[:, a.names["Quiver"]]
    tip = Rotation.from_euler("z", -0.087).apply([0, 0.4421 - 0.24, 0]) + [
        0.042,
        0.24,
        0,
    ]
    point = QUIVER_ROTATION @ (QUIVER_SCALE * tip) + QUIVER_OFFSET
    target = (q[:, :3, 3] + q[:, :3, :3] @ point) * px
    pose = align(x, m, center, axis, target, m[:, 3] @ axis)
    for node, delta in corrections(nodes, m, pose):
        r = a.nodes[node].name, "rotation"
        tr[r] = tr[r].copy()
        tr[r][key] = (
            Rotation.from_quat(tr[r][key]) * Rotation.from_rotvec(delta[0])
        ).as_quat()
    for node, bend in bones:
        tr[node, "rotation"][key] = Rotation.from_rotvec(0.72 * bend).as_quat()


def equipment(a, d, data):
    line = scale_length(cord(), HEIGHT / 1.78)
    parts = {
        "Bow": (field_bow(), HEIGHT / 1.78),
        "Quiver": (fitted_quiver(), 1),
        "Upper string": (line, 1),
        "Lower string": (line, 1),
        "Arrow": (scale_length(arrow(), 1.90 / 1.991), 1),
    }
    for name, ((v, n, c, f), size) in parts.items():
        if name == "Bow":
            # Retain enough contrast for the horn nocks to survive at sprite size.
            c[np.abs(v[:, 1]) > 0.578] *= 1.48
            c = np.minimum(c, 1.0)
        (p,) = d["meshes"][a.nodes[a.names[name]].mesh]["primitives"]
        for field, values in zip(
            ("POSITION", "NORMAL", "COLOR_0"), (v * size, n, c), strict=True
        ):
            p["attributes"][field] = _attribute(d, data, values)
        p["indices"] = _attribute(d, data, f.ravel(), True)
        d["materials"][p["material"]]["pbrMetallicRoughness"].update(
            metallicFactor=0.03, roughnessFactor=0.69
        )


def goals(a, w, px, side):
    """Match the actual bow in each key, including actions named for swords."""
    bow = w[:, a.names["Bow"]]
    y = unit(bow[:, :3, 1])
    z = unit(bow[:, :3, 2])
    b = bow[:, :3, 3] * px
    left_wrist = w[:, a.names["LeftHand"], :3, 3] * px - b
    right_wrist = w[:, a.names["RightHand"], :3, 3] * px - b
    # In melee the hands move from the leather winding onto the curved limbs.
    # Grip each at its tangent. Recover the sign even when the bow turns over.
    station = (left_wrist * y).sum(1)
    two = np.abs(station) > 3.4
    sign = np.where(station < 0, -1.0, 1.0)
    left = side == "Left"
    right_station = (right_wrist * y).sum(1)
    if left:
        held = norm(left_wrist - station[:, None] * y)[:, 0] < 10.2
        direction = y * np.where(two, -sign, 1)[:, None]
        length = sign * np.clip(abs(station) - 0.5, 4, 12)
    else:
        held = (
            two
            & (norm(right_wrist - right_station[:, None] * y)[:, 0] < 5.65)
            & (right_station * sign < 0)
        )
        direction = y * sign[:, None]
        length = -sign * np.clip(abs(right_station) - 0.5, 4, 12)
    held &= norm(bow[:, :3, 1])[:, 0] > 0.01
    length = np.where(two, length, 0)[:, None]
    depth = 0.129 * HEIGHT * px
    tip = 0.356 * HEIGHT * px
    offset = -depth * (length / tip) ** 2
    target = b + length * y + offset * z
    tangent = unit(
        direction
        - 2 * depth * length / tip**2 * z * (y * direction).sum(1, keepdims=True)
    )
    if not left:
        shaft = w[:, a.names["Arrow"]]
        draw = norm(shaft[:, :3, 1])[:, 0] > 0.01
        held |= draw
        target[draw] = shaft[draw, :3, 3] * px
        tangent[draw] = y[draw]
    return held, target, tangent


def aim(name, a, w, tr, px):
    """Lift the incoming shaft over the thumb, then rest it beside the riser."""
    shaft = w[:, a.names["Arrow"]]
    if ("Arrow", "rotation") in tr:
        tr["Arrow", "rotation"] = tr["Arrow", "rotation"].copy()
    for k in np.flatnonzero(norm(shaft[:, :3, 1])[:, 0] > 0.01):
        if (name == "TransitionLoadingBow" and k <= 2) or (
            name == "TransitionUnloadBow" and k >= 2
        ):
            continue
        bow = w[k, a.names["Bow"]]
        origin = shaft[k, :3, 3]
        carry = (name == "TransitionLoadingBow" and k == 3) or (
            name == "TransitionUnloadBow" and k == 1
        )
        target = (
            bow[:3, 3]
            + bow[:3, :3] @ ([-2.3, 3.54, 0] if carry else [-0.82, 2.52, 0]) / px
        )
        tr["Arrow", "rotation"][k] = _axes(target - origin, bow[:3, 1])


def fit_hands(a, w, traces, ranges, px, side, hand):
    bones, center, axis = hand
    held, target, direction = goals(a, w, px, side)
    frames = np.flatnonzero(held)
    nodes, anchors, bases, rest = arm(a, side, w[frames], px)
    # Discontinuities prevent velocity coupling across unrelated clips.
    clock = frames + np.searchsorted([r[0] for r in ranges], frames, side="right")
    pose = solve(
        anchors, bases, center, axis, target[frames], direction[frames], rest, clock
    )
    for node, delta in corrections(nodes, bases, pose):
        key = (a.nodes[node].name, "rotation")
        angles = np.zeros((len(w), 3))
        angles[frames] = delta
        for tr, r in zip(traces, ranges, strict=True):
            if held[r].any():
                tr[key] = (
                    Rotation.from_quat(tr[key]) * Rotation.from_rotvec(angles[r])
                ).as_quat()
    for node, bend in bones:
        for tr, r in zip(traces, ranges, strict=True):
            if held[r].any():
                tr[node, "rotation"] = Rotation.from_rotvec(
                    held[r, None] * bend
                ).as_quat()


def clear(a, w, tr, px):
    """Push the undrawn bow out of the hood and torso before fitting hands."""
    if ("Bow", "translation") not in tr or norm(
        w[:, a.names["Arrow"], :3, 1]
    ).max() > 0.01:
        return
    b = w[:, a.names["Bow"]]
    live = norm(b[:, :3, 1])[:, 0] > 0.01
    if not live.any():
        return

    def pos(key):
        return w[:, a.names[key], :3, 3] * px

    centers = np.stack(
        [
            0.54 * pos("Head") + 0.46 * pos("head_end"),
            pos("Spine02"),
            pos("Spine01"),
            pos("Spine"),
        ],
        axis=1,
    )
    radii = np.array([5.35, 4.7, 4.5, 4.25])
    half = 0.356 * HEIGHT * px
    along = np.linspace(-half, half, 41)
    depth = -0.129 * HEIGHT * px
    y = np.tile(along, 2)
    z = np.r_[depth * (along / half) ** 2, np.full_like(along, depth)]
    line = (
        pos("Bow")[:, None]
        + b[:, None, :3, 1] * y[None, :, None]
        + b[:, None, :3, 2] * z[None, :, None]
    )
    radial = line[:, :, None] - centers[:, None]
    shift = np.zeros((len(w), 3))
    for _ in range(6):
        rel = radial + shift[:, None, None]
        distance = norm(rel)[..., 0]
        overlap = radii - distance
        i, j = np.unravel_index(
            overlap.reshape(len(w), -1).argmax(1), overlap.shape[1:]
        )
        pick = np.arange(len(w)), i, j
        shift += unit(rel[pick]) * overlap[pick][:, None].clip(min=0)
    shift /= np.maximum(1, norm(shift) / 4.3)
    shift[~live] = 0
    for part in ("Bow", "Upper string", "Lower string"):
        key = part, "translation"
        tr[key] = tr[key] + shift / px
        w[:, a.names[part], :3, 3] += shift / px


def separate(a, tr, px, hands):
    """Stop the clasped hands passing through each other as the bow drops."""
    w = world_matrices(a, tr)
    separation = unit(
        w[:, a.names["LeftArm"], :3, 3] - w[:, a.names["RightArm"], :3, 3]
    )
    for side, sign in (("Left", 1), ("Right", -1)):
        held = (hands[side][0][0][0], "rotation")
        grips = tr.get(held)
        movement = sign * 2.7 * separation
        if grips is not None:
            movement[Rotation.from_quat(grips).magnitude() > 0.1] = 0
        nodes, anchors, bases, _ = arm(a, side, w, px)
        moved = bases.copy()
        turns = reach(anchors, movement * 0.5)
        moved[:, :3] = turns @ turns @ bases[:, :3]
        for node, delta in corrections(nodes, bases, moved):
            key = (a.nodes[node].name, "rotation")
            tr[key] = (
                Rotation.from_quat(tr[key]) * Rotation.from_rotvec(delta)
            ).as_quat()


def unwind(a, tr):
    """Split the fast finishing strike between collar and arm without moving the hand."""
    chain = ["RightShoulder", "RightArm", "RightForeArm", "RightHand"]
    keys = [(name, "rotation") for name in chain]
    source = [Rotation.from_quat(tr[key]) for key in keys]
    axes = unit(np.array([a.nodes[a.names[k]].translation for k in chain[1:]]))
    n = len(source[0])

    def rolled(x):
        # Twist about each outgoing bone. Inverse twist in the child keeps
        # the hand's world transform and all segment endpoints unchanged.
        moved = source.copy()
        for i, angle in enumerate(x.reshape(3, n)):
            turn = Rotation.from_rotvec(angle[:, None] * axes[i])
            moved[i] = moved[i] * turn
            moved[i + 1] = turn.inv() * moved[i + 1]
        return moved

    def objective(x):
        steps = np.concatenate([(q[:-1].inv() * q[1:]).magnitude() for q in rolled(x)])
        return np.r_[x, 15 * np.maximum(steps - 2.21, 0)]

    solved = least_squares(objective, np.zeros(3 * n), max_nfev=12)
    for key, q in zip(keys, rolled(solved.x), strict=True):
        tr[key] = q.as_quat()


def build(src, dst):
    if src.resolve() == dst.resolve():
        raise ValueError("Use a separate output")
    a, d = subset(src, ())
    data = bytearray(a.data)
    px = prop_scale(a, BANK)
    hands = rig(a, d, data, px, BANK, GRIPS)
    equipment(a, d, data)
    traces = []
    ranges = []
    world = []
    offset = 0
    for c in d["animations"]:
        times, tr, _ = read(a, c)
        if len(times) != len(c["extras"]["frames"]) + 1:
            raise ValueError("Expected native keys")
        w = world_matrices(a, tr)
        clear(a, w, tr, px)
        aim(c["name"], a, w, tr, px)
        traces.append(tr)
        world.append(w)
        ranges.append(np.arange(len(w)) + offset)
        offset += len(w)
    world = np.concatenate(world)
    for side, hand in hands.items():
        fit_hands(a, world, traces, ranges, px, side, hand)
    for c, tr in zip(d["animations"], traces, strict=True):
        loop = c["extras"]["loop"]
        if c["name"] in (
            "DyingUpright",
            "DyingBow",
            "DyingSword",
            "BeingDead",
            "BeingDeadBow",
            "BeingDeadSword",
        ):
            separate(a, tr, px, hands)
        if c["name"] in ("TransitionLoadingBow", "TransitionUnloadBow"):
            draw_from_quiver(
                a,
                tr,
                px,
                hands["Right"],
                1 if c["name"] == "TransitionLoadingBow" else 3,
            )
        for side in hands:
            balance(a, tr, side, loop)
        if c["name"] == "ExecutingSword":
            unwind(a, tr)
        for (node, kind), v in tr.items():
            if isinstance(node, str):
                if not (
                    (
                        kind == "rotation"
                        and node.endswith(("Shoulder", "Arm", "Hand", "Arrow"))
                    )
                    or (
                        kind == "translation"
                        and node in ("Bow", "Upper string", "Lower string")
                    )
                ):
                    continue
                node = a.names[node]
            append_track(d, data, c, (node, kind), validate(v, kind, len(v) - 1, loop))
    save(dst, d, data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
