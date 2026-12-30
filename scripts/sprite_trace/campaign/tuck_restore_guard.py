"""Recover Tuck’s free hand from the combat sprites and check his interpolated arcs.

Run on the restored motion fit, before foot_heading. No new keys are added.
"""

import argparse
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import torch
from scipy.spatial.transform import Rotation

from carryfit import subset
from repair_cast import save
from tuck_restore import NAME, check, timeline, write_track
from tuck_restore_contacts import fit
from tuck_restore_ik import setup, solve
from tuck_restore_motion import seed
from tuck_restore_posture import adjust_head, px

# Free-hand centers in sprite pixels, triangulated from bright skin patches
# across the 16 views. Use neighboring poses to bridge obscured fingertips.
# Several attacks share the ready pose. Only guide the prefix where it is
# absent from the preceding pass.
READY = (19, 18, -2)
FREE = {
    "TransitionRaisingSword": [[12, 26, 5], [14, 24, 4], [14, 25, 2], [14, 27, 1]],
    "TransitionLoweringSword": [
        READY,
        [19, 21, -5],
        [19, 24, -9],
        [17, 27, -11],
        [14, 29, -4],
        [14, 24, 4],
        [12, 26, 5],
    ],
    "WalkingSword": [READY, [19, 19, 4], [20, 18, 4], [21, 17, 3], [20, 18, 0]],
    "StrafingRightSword": [
        READY,
        [18, 18, -2],
        [18, 17, -2],
        [18, 16, -2],
        [18, 17, -2],
        [19, 17, -2],
    ],
    "StrikingRightSmalltalk": [
        READY,
        [17, 22, -4],
        [15, 24, -9],
        [13, 24, -11],
        [13, 24, -11],
        [18, 22, -7],
    ],
    "StrikingLeftSmalltalk": [READY],
    "ParryingRightSmalltalk": [
        READY,
        [18, 20, -4],
        [16, 22, -7],
        [15, 21, -8],
        [15, 21, -8],
        [18, 22, -4],
    ],
    "ParryingLeftSmalltalk": [
        READY,
        [17, 19, -2],
        [14, 19, -5],
        [13, 16, -6],
        [13, 16, -6],
        [14, 19, -6],
    ],
    "StrikingLowRightSmalltalk": [
        READY,
        [16, 21, -6],
        [17, 23, -5],
        [16, 24, -4],
        [16, 24, -4],
        [18, 20, -3],
    ],
    "StrikingLowLeftSmalltalk": [
        READY,
        [9, 20, -15],
        [11, 24, -13],
        [16, 24, -7],
        [16, 24, -7],
        [19, 20, -4],
    ],
    "ParryingLowRightSmalltalk": [
        READY,
        [18, 18, -3],
        [16, 18, -6],
        [16, 18, -9],
        [16, 18, -9],
        [18, 18, -6],
    ],
    "ParryingLowLeftSmalltalk": [
        READY,
        [18, 16, -7],
        [17, 13, -10],
        [15, 13, -12],
        [15, 13, -12],
        [18, 14, -7],
    ],
    "StrikingStraightSword": [
        READY,
        [20, 20, -7],
        [18, 22, -5],
        [18, 22, -5],
        [19, 20, -3],
    ],
    "StrikingStraightStrongSword": [
        READY,
        [17, 16, -4],
        [17, 15, -8],
        [14, 14, -8],
        [11, 15, -6],
        [11, 15, -6],
        [16, 17, -6],
    ],
    "TransitionWaitingSwordParryingSword": [[19, 21, -1], [20, 22, -2], [20, 24, -5]],
    "ParryingSword": [[20, 24, -5]],
    "ParryingLowSword": [
        [20, 24, -5],
        [15, 14, -5],
        [22, 27, -1],
        [24, 43, 2],
        [24, 43, 2],
        [24, 32, 2],
        READY,
    ],
    "BeingWeakSword": [
        [17, 15, -5],
        [17, 14, 0],
        [16, 15, 1],
        [15, 15, 2],
        [13, 15, 3],
        [15, 15, 2],
        [16, 15, 1],
        [17, 14, 0],
        [17, 15, -5],
    ],
    "BeingHitSword": [READY, [19, 20, -4], [20, 19, 1], [19, 20, -4]],
    "BeingStunnedSword": [READY, [16, 16, -3], [15, 15, -4], [16, 16, -3]],
    "StandingUpSword": [
        [13, 9, -3],
        [14, 15, 0],
        [17, 21, 3],
        [15, 18, 10],
        [13, 14, 17],
        [17, 15, 13],
        [19, 16, 6],
        READY,
    ],
    "ExecutingSword": [READY],
    "StrikingSemiroundRightSword": [READY],
    "StrikingSemiroundLeftSword": [READY],
    "StrikingRoundLeftSword": [READY],
    "StrikingRoundRightSword": [READY],
}
FREE["WalkingBackwardsSword"] = FREE["WalkingSword"][::-1]
FREE["StrafingLeftSword"] = FREE["StrafingRightSword"][::-1]
FREE["TransitionParryingSwordWaitingSword"] = FREE[
    "TransitionWaitingSwordParryingSword"
][::-1]


def stand(a, m, spans):
    b = a.transforms()
    rows = spans["StandingUpSword"]
    sword = slice(rows.start + 3, rows.stop)
    plain = slice(spans["StandingUp"].start + 3, spans["StandingUp"].stop)
    h = a.names["Head"]
    j = a.names["neck"]
    sp = a.names["Spine"]
    out = m.copy()
    # Carry the unarmed nod over to the same part of the get-up, preserving the sword timing.
    for node in [j, h, a.names["head_end"], a.names["headfront"]]:
        out[sword, node] = m[sword, sp] @ np.linalg.solve(m[plain, sp], m[plain, node])
    R = out[sword, h, :3, :3] @ np.linalg.inv(b[h, :3, :3])
    pitch = np.degrees(np.arcsin(R[:, 1, 2].clip(-1, 1)))
    out[sword] = adjust_head(a, out[sword], 0.90 * np.maximum(pitch - 7, 0))
    return out


def refit(a, m, spans):
    # Match the free arm while keeping the observed grip fixed.
    for name, points in FREE.items():
        if len(points) > spans[name].stop - spans[name].start:
            raise ValueError(f"Too many free-hand observations for {name}")
    rows = {
        spans[name].start + i: v
        for name, points in FREE.items()
        for i, v in enumerate(points)
    }
    idx = np.array(sorted(rows))
    targets = np.array([rows[i] for i in idx])
    w = m[idx]
    marker = w[:, a.names["RightGrasp"], :3, 3] * px(a)
    goals = np.stack([marker, targets], 1)
    mace = w[:, a.names["Mace"]]
    tipped = marker + 8.85 * mace[:, :3, 1]
    start = seed(a, w, goals, tipped)
    for j in ("RightArm", "RightForeArm", "RightHand"):
        start[:, a.names[j]] = w[:, a.names[j]]
    arr = setup(a, start, {}, px(a))
    links = []
    for sl in spans.values():
        sub = np.flatnonzero((idx >= sl.start) & (idx < sl.stop))
        links.extend(pairwise(sub))
    arr["links"] = np.array(links)
    obs = np.concatenate([goals, np.full((*goals.shape[:2], 1), 3.0)], axis=-1)
    A, E, H = solve(arr, (obs, None, None))
    b = a.transforms()
    out = m.copy()
    for joint, Q in zip(("LeftArm", "LeftForeArm", "LeftHand"), (A, E, H)):
        j = a.names[joint]
        out[idx, j, :3, :3] = Q[:, 1] @ b[j, :3, :3]
    return out, np.isin(np.arange(len(m)), idx)


def write(a, m, d, spans, dst, active):
    b = bytearray(a.data)
    head = np.zeros(len(m), bool)
    head[spans["StandingUpSword"]] = True
    for node, parent in [("neck", "Spine"), ("Head", "neck")]:
        i = a.names[node]
        R = np.linalg.solve(m[:, a.names[parent]], m[:, i])
        q = Rotation.from_matrix(R[:, :3, :3]).as_quat()
        write_track(d, b, i, "rotation", q, spans, act=head)
        write_track(d, b, i, "translation", R[:, :3, 3], spans, act=head)
    for node, parent in [
        ("LeftArm", "LeftShoulder"),
        ("LeftForeArm", "LeftArm"),
        ("LeftHand", "LeftForeArm"),
    ]:
        i = a.names[node]
        R = np.linalg.solve(m[:, a.names[parent]], m[:, i])
        q = Rotation.from_matrix(R[:, :3, :3]).as_quat()
        write_track(d, b, i, "rotation", q, spans, act=active)
    dst.parent.mkdir(exist_ok=True)
    save(dst, d, b)


def build(src, dst, samples=24):
    if src.name != NAME + ".glb" or dst.name != src.name or samples < 1:
        raise ValueError("Expected Friar Tuck.glb and a positive sample count")
    if src.resolve() == dst.resolve() or dst.exists() and dst.samefile(src):
        raise ValueError("Use a separate output directory")
    a, d = subset(src, ("",))
    if (
        len(a.v) != 34384
        or len(a.ids) != 34
        or not {"RightGrasp", "LeftDrape", "RightDrape"}.issubset(a.names)
    ):
        raise ValueError("Expected the restored Tuck motion fit")
    m, spans = timeline(a)
    if len(m) != 726:
        raise ValueError("Expected Tuck’s 726 native keys")
    poses, active = refit(a, stand(a, m, spans), spans)
    dst.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        first = Path(tmp) / "arms" / dst.name
        write(a, poses, d, spans, first, active)
        actor, doc = subset(first, ("",))
        result = Path(tmp) / dst.name
        fit(actor, doc, result)
        check(result, a, px(a), samples)
        result.replace(dst)
    print(
        f"Tuck fitted {np.count_nonzero(active)} free-hand keys and checked {len(m)*samples} poses"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    p.add_argument("--samples", type=int, default=24)
    torch.set_num_threads(1)
    build(**vars(p.parse_args()))
