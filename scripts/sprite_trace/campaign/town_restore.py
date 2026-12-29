"""Adapt RobinTown's restored hands, arms, hood and equipment.

Run on the dense RobinTown.glb after restore_body.build. Use --sprite to
preserve the wider limb and string silhouettes for small viewport sizes.
"""

import argparse
from pathlib import Path

import numpy as np
from archer_restore import BEND, closure
from archer_restore_reach import reach
from carryfit import subset
from guard_restore_hand import Layout, rig
from guard_restore_ik import arm, corrections, exp, log
from halberd import prop_scale
from repair_cast import append_track, save, validate
from scipy.ndimage import gaussian_filter1d
from scipy.spatial.transform import Rotation
from stock_playback import world_matrices
from town_restore_gear import replace
from town_restore_hat import tuck
from town_restore_path import (
    EQUIP,
    LOAD,
    STOW,
    SWING,
    UNLOAD,
    fetch,
    guide,
    offset,
    solve,
)

# Joint pivots and blend windows were fitted to the skin at half and full
# curl. A closed hand is only 4.4 pixels long here. The other bow rigs
# have knuckles beyond that distance, leaving these fingertips straight.
LAYOUTS = {
    ("RobinTown", "Left"): Layout(
        (
            (-0.95891, -2.05246, BEND),
            (-1.80808, -3.45, 1.11),
            (-1.05, -4.31, 0.79),
            (-0.02, -0.91411, 0.34606),
            (-0.02329, -2.34269, -0.44926),
        ),
        (2.41767, 3.00215, 3.69148, 1.09350, 1.48223),
        (1.91, 1.00663, 0.60925, 1.05923, 1.16539),
        (-0.32, -2.07, 1.93),
        thumb_scale=2,
    ),
    ("RobinTown", "Right"): Layout(
        (
            (-0.66898, -2.05185, BEND),
            (-1.56011, -3.45, 1.11),
            (-0.78, -4.31, 0.79),
            (0.19239, -0.94559, 0.38477),
            (0.18467, -2.42056, -0.30359),
        ),
        (2.50541, 3.05628, 3.74109, 1.17039, 1.49323),
        (1.91, 1.01317, 0.61033, 1.04862, 1.2078),
        (-0.05, -2.07, 1.99),
        thumb_scale=2,
    ),
}


def adjust(a, clip, hands, px):
    tracks = {
        (a.nodes[ch["target"]["node"]].name, ch["target"]["path"]): a.get(
            clip["samplers"][ch["sampler"]]["output"]
        ).astype(float)
        for ch in clip["channels"]
    }
    if not any((side + "Curl1", "rotation") in tracks for side in hands):
        return
    name = clip["name"]
    w = world_matrices(a, tracks)
    step = max(1, (len(w) - 2) // max(1, len(clip["extras"]["frames"]) - 1))
    time = np.arange(len(w)) / step
    count = len(w)
    edited = {}
    for side, hand in hands.items():
        first, axis = hand.bends[0]
        q = tracks.get((side + "Curl1", "rotation"))
        if q is None and side == "Left" and name == SWING:
            q = np.tile([0.0, 0.0, 0.0, 1.0], (count, 1))
        if q is None:
            continue
        amount = closure(q, axis)
        fetching = side == "Right" and name in (LOAD, UNLOAD)
        if fetching:
            lift = fetch(w, a, px, name, time)
            amount = np.where(
                (time < 2 if name == LOAD else time > 2), lift[:, 0], amount
            )
            edited[first, "rotation"] = Rotation.from_rotvec(
                axis * amount[:, None]
            ).as_quat()
        detour = side == "Left" and name in (SWING, EQUIP, STOW)
        if side == "Left" and name in (EQUIP, STOW):
            stage = time - 2 if name == EQUIP else 6 - time
            amount = np.clip(1 + stage * 2.7, 0, 1)
            edited[first, "rotation"] = Rotation.from_rotvec(
                axis * amount[:, None]
            ).as_quat()
        if not amount.any() and not detour:
            continue
        for node, vec in hand.bends[1:]:
            edited[node, "rotation"] = Rotation.from_rotvec(
                vec * amount[:, None]
            ).as_quat()
        nodes, anchors, bases, _ = arm(a, side, w, px)
        h = nodes[-1]
        delta = np.array(a.nodes[a.names[side + "Grasp"]].translation) - hand.marker
        shift = (w[:, h, :3, :3] @ delta) * amount[:, None] * px
        if detour or fetching:
            if fetching:
                shift += lift[:, 1:]
            else:
                shift += offset(name, time)
            turns = solve(anchors, shift)
            if name in (EQUIP, STOW):
                weight = np.clip(7 - np.abs(time - 4.45) * 3.25, 0, 1)
                v = log(turns)
                turns = exp(
                    v + weight[:, None, None] * (gaussian_filter1d(v, 2, axis=0) - v)
                )
            if fetching:
                v = log(turns)
                turns = exp(gaussian_filter1d(v, 1, axis=0))
        else:
            turns = reach(anchors, shift)
        pose = bases.copy()
        pose[:, :3] = turns @ bases[:, :3]
        for node, angle in corrections(nodes, bases, pose):
            key = a.nodes[node].name, "rotation"
            edited[node, "rotation"] = (
                Rotation.from_quat(tracks[key]) * Rotation.from_rotvec(angle)
            ).as_quat()
        segments = np.diff(anchors, axis=1)
        error = shift - ((turns @ segments[..., None])[..., 0] - segments).sum(1)
        if detour or fetching:
            error /= np.maximum(1, np.linalg.norm(error, axis=1, keepdims=True) / 1.3)
        shoulder = nodes[0]
        spine = next(i for i, node in enumerate(a.nodes) if shoulder in node.children)
        key = side + "Shoulder", "translation"
        if key in tracks:
            raise ValueError("Unexpected shoulder translations")
        translation = np.tile(a.nodes[shoulder].translation, (count, 1))
        translation += np.linalg.solve(w[:, spine, :3, :3], error[..., None] / px)[
            ..., 0
        ]
        edited[shoulder, "translation"] = translation
    if name in (STOW, EQUIP, UNLOAD, LOAD):
        for (node, kind), values in edited.items():
            if node < len(a.nodes):
                tracks[a.nodes[node].name, kind] = values
        for label, info in hands.items():
            tracks[label + "Grasp", "translation"] = np.tile(info.marker, (count, 1))
        moved = world_matrices(a, tracks)
        guide(tracks, a, moved, clip, px, edited)
    for (node, kind), values in edited.items():
        yield (node, kind), validate(values, kind, count - 1, clip["extras"]["loop"])


def build(src, dst, *, sprite=False):
    if src.resolve() == dst.resolve():
        raise ValueError("Use a separate output")
    a, doc = subset(src, ())
    px = prop_scale(a, "RobinTown")
    data = bytearray(a.data)
    hands = rig(a, doc, data, "RobinTown", px, layouts=LAYOUTS)
    for side, hand in hands.items():
        doc["nodes"][a.names[side + "Grasp"]]["translation"] = hand.marker.tolist()
    replace(a, doc, data, sprite)
    for c in doc["animations"]:
        for key, values in adjust(a, c, hands, px):
            append_track(doc, data, c, key, values)
    tuck(a, doc, data, px)
    save(dst, doc, data)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    p.add_argument(
        "--sprite", action="store_true", help="Keep the thicker bow and cord"
    )
    args = p.parse_args()
    build(args.src, args.dst, sprite=args.sprite)
