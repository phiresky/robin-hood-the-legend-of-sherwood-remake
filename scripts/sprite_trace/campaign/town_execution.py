"""Recover the low sweep, overhead windup and held sword impact in RobinTown."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import align
from greatsword_hands import fit_grip
from guard_bank import solve
from halberd import prop_scale
from halberd_hands import frame as hand_frame
from repair_cast import refit
from spatial_splat import Renderer
from stock_playback import world_matrices
from town_blade import trace

ACTION = "ExecutingSword"


def pose(a, tr):
    """Start from the forward-facing stance to avoid a reversed shoulder fit."""
    w = world_matrices(a, tr)
    for k, yaw in enumerate([0, 0, -12, -30, -44, -50, -44]):
        if k < 2:
            continue
        for key in tr:
            if key[0] in [
                "Hips",
                "LeftUpLeg",
                "RightUpLeg",
                "LeftLeg",
                "RightLeg",
                "LeftFoot",
                "RightFoot",
                "Spine",
                "Spine01",
                "Spine02",
                "Neck",
                "Head",
            ] or key[0].endswith(("Shoulder", "Arm", "Hand")):
                tr[key][k] = tr[key][1]
        q = Rotation.from_euler("y", yaw, degrees=True)
        for n in ["Spine", "Spine01", "Spine02"]:
            parent = next(
                i for i, node in enumerate(a.nodes) if a.names[n] in node.children
            )
            P = Rotation.from_matrix(w[1, parent, :3, :3])
            key = n, "rotation"
            tr[key][k] = (
                P.inv() * (q ** (1 / 3)) * P * Rotation.from_quat(tr[key][1])
            ).as_quat()
        for n in ("Quiver", "Bow", "Upper string", "Lower string", "Scabbard"):
            if (n, "translation") not in tr:
                continue
            R = q if n != "Scabbard" else Rotation.identity()
            tr[n, "rotation"][k] = (
                R * Rotation.from_quat(tr[n, "rotation"][1])
            ).as_quat()
            hip = w[1, a.names["Hips"], :3, 3]
            tr[n, "translation"][k] = hip + R.apply(tr[n, "translation"][1] - hip)


# Approximate grip and tip triangulated from headings 0, 4, 8 and 12.
targets = {
    2: ([-6, 32, 18], [-7, 12, 26]),
    3: ([-12, 27, 12], [-14, 10, -3]),
    4: ([-17, 27, -15], [-19, 35, -36]),
    5: ([-17, 35, -14], [-9, 53, -32]),
    6: ([-12, 39, -12], [3, 49, -30]),
    7: ([-10, 37, 19], [-19, 57, 19]),
}


def aim(k, O, D):
    if k not in targets:
        return O, D
    grip, tip = map(np.asarray, targets[k])
    delta = tip - grip
    return grip, delta / np.linalg.norm(delta)


def grip(bank, c, a, tr, initial):
    px = prop_scale(a, bank)
    w = world_matrices(a, tr)[:-1]
    sword = w[:, a.names["Sword"]]
    bind = a.transforms()
    target = []
    for k, m in enumerate(sword):
        o = m[:3, 3] * px
        axis = m[:3, 1]
        shoulder = w[k, a.names["RightArm"], :3, 3] * px
        target.append(
            aim(k, o, axis)
            if initial
            else trace(bank, c, k, o, axis, shoulder, local=True)
        )
    O, D = map(np.array, zip(*target, strict=True))
    hand = a.names["RightHand"]
    along = w[:, hand, :3, :3] @ np.linalg.solve(
        bind[hand, :3, :3], hand_frame("Right")[:, 2]
    )
    D[(D * along).sum(1) < 0] *= -1
    edges = np.array([np.arange(len(w) - 1), np.arange(1, len(w))])
    _, T = fit_grip(
        a, w, edges, bind, px, "Right", False, np.ones(len(w), bool), O, D, 0.0
    )
    for j, key in enumerate(["RightShoulder", "RightArm", "RightForeArm", "RightHand"]):
        v = tr[key, "rotation"]
        v[:-1] = (Rotation.from_quat(v[:-1]) * Rotation.from_matrix(T[:, j])).as_quat()
    for k, (_, axis) in enumerate(target):
        old = Rotation.from_quat(tr["Sword", "rotation"][k])
        rot = Rotation.from_matrix(align(old.apply([0.0, 1.0, 0.0]), axis)) * old
        tr["Sword", "rotation"][k] = rot.as_quat()


def refine(src, dst):
    if src.name != "RobinTown.glb" or src.resolve() == dst.resolve():
        raise ValueError("Use RobinTown.glb and a separate output")
    gpu = Renderer()

    def step(b, c, a, tr, orig):
        if len(c.extras["frames"]) != 13 or c.extras["actionDone"] != 9:
            raise ValueError("Unexpected sword strike timing")
        if stage == 0:
            pose(a, tr)
        if stage % 2 == 0:
            grip(b, c, a, tr, stage == 0)
        else:
            solve(
                gpu, b, c, a, tr, 30 if stage == 1 else 16, mobile=True, lock_ends=True
            )
        tr["Sword", "translation"][:-1] = world_matrices(a, tr)[
            :-1, a.names["RightGrasp"], :3, 3
        ]
        if stage == 3:
            # The impact and the following action event share one sprite pose.
            for values in tr.values():
                values[9] = values[8]

    try:
        # Re-read each intermediate so the optimizer uses the exported transforms.
        with TemporaryDirectory() as work:
            for stage in range(4):
                path = Path(work) / str(stage) / src.name if stage < 3 else dst
                path.parent.mkdir(parents=True, exist_ok=True)
                refit(src, path, only={ACTION}, hook=step)
                src = path
    finally:
        gpu.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    args = parser.parse_args()
    refine(args.src, args.dst)
