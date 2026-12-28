"""Solve both arms and stock together through the crossbow swing after stock_stride."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation as R

from carryfit import subset
from guard_bank import solve
from halberd import prop_scale
from precision_feet import place_boot, world
from reconstruct_bow import _crossbow
from repair_cast import refit, tracks_for
from spatial_splat import Renderer
from stock_playback import axes

# Each entry identifies a source frame that matches across all 16 directions.
# Copy poses, leaving timing, frame events and motion in the destination.
RR = "StrikingRoundRightSword"
RL = "StrikingRoundLeftSword"
RIGHT = "StrikingRightSword"
LEFT = "StrikingLeftSword"
SOURCES = {
    RR: [(RR, i) for i in [0, 1, 2, 3, 4, 5, 6, 7, 8, 0]],
    RL: [(RR, 0)] + [(RL, i) for i in [1, 1, 3, 4, 5, 6, 7, 8, 9]],
    RIGHT: [(RR, i) for i in [0, 1, 2, 3, 3, 4]] + [(RIGHT, 6), (RR, 8)],
    LEFT: [(RR, 0)] + [(RL, i) for i in [1, 1, 3, 3, 4, 5]] + [(LEFT, 7)],
}
for name in [RR, RL]:
    SOURCES[name.replace("Round", "Semiround")] = SOURCES[name]

# Right and left toe coordinates (x,z) for each step.
BOOTS = [
    (-6, 2, 8.6, 4),
    (-6, 2, 8, -6),
    (-6, 8, 8, -6),
    (-6, 5, 8, 0),
    (-7, 4, 8.6, 4),
    (-6, 8, 6, 6),
    (-6, 2, 6, -3),
]
STEPS = {
    "StrikingLeftSword": "01111223",
    "StrikingRoundLeftSword": "0111225140",
    "StrikingRightSword": "00444400",
    "StrikingRoundRightSword": "0044466600",
}


def grip(
    a,
    tr,
    i,
    px,
    offsets=(-7.5, 0.4),
    stock=(0.036, 0.84),
    *,
    palms=None,
    weapon="Crossbow",
    wrist_extension=None,
):
    """Damped least squares with a pose prior. No bone translations change."""
    if weapon != "Crossbow" and palms is None:
        raise ValueError("A fixed prop needs explicit palm positions")
    if palms is not None:
        # A released hand can have a separate target (ground, bottle).
        # Lock the stock in its measured pose while solving the two arms.
        stock = (0, 0)
    sides = ["Right", "Left"]
    joints = ["Spine"] + [
        s + j for s in sides for j in ("Shoulder", "Arm", "ForeArm", "Hand")
    ]
    ids = [a.names[j] for j in joints]
    scale = np.array([0.18] + [0.34, 0.25, 0.23, 0.27] * 2)
    keys = [(j, "rotation") for j in joints] + [(weapon, "rotation")]
    # A closed glove follows wrist roll. An open palm extends along the
    # forearm, independent of the wrist's rotation.
    markers = np.array(
        [
            wrist_extension is None
            or (
                (s + "Curl1", "rotation") in tr
                and R.from_quat(tr[s + "Curl1", "rotation"][i]).magnitude() > 0.45
            )
            for s in sides
        ]
    )
    rest = R.from_quat([tr[key][i] for key in keys])
    keypos = (weapon, "translation")
    origin = tr[keypos][i].copy() * px
    for _ in range(22):
        w = world(a, tr, i)
        rot = R.from_quat([tr[key][i] for key in keys])
        pos = tr[keypos][i] * px
        D = axes(tr, i) if palms is None else rot.as_matrix()[-1]
        if wrist_extension is None:
            grasp = w[[a.names[s + "Grasp"] for s in sides], :3, 3] * px
        else:
            wrists = w[[a.names[s + "Hand"] for s in sides], :3, 3]
            forearms = w[[a.names[s + "ForeArm"] for s in sides], :3, 3]
            axis = wrists - forearms
            grasp = (
                wrists
                + wrist_extension * axis / np.linalg.norm(axis, axis=1, keepdims=True)
            ) * px
            for j in np.flatnonzero(markers):
                grasp[j] = w[a.names[sides[j] + "Grasp"], :3, 3] * px
        goal = pos + np.asarray(offsets)[:, None] * D[:, 2] if palms is None else palms
        diff = (goal - grasp).ravel()
        axis = w[ids, :3, :3].transpose(0, 2, 1).copy()
        axis /= np.linalg.norm(axis, axis=2, keepdims=True)
        # A local rotation moves a point by the cross product of its
        # world axis and lever arm. The spine affects both palms.
        J = np.cross(axis[None], (grasp[:, None] - w[ids, :3, 3] * px)[:, :, None, :])
        if wrist_extension is not None:
            # This palm estimate follows the forearm, independent of wrist roll.
            J[:, np.array([4, 8])[~markers]] = 0
        J[1, 1:5] = 0
        J[0, 5:9] = 0
        mat = J.transpose(0, 3, 1, 2).reshape(6, -1)
        arm = (
            np.cross(D.T[None], (pos - goal)[:, None, :])
            .transpose(0, 2, 1)
            .reshape(6, 3)
        )
        jac = np.c_[mat, arm, -np.tile(np.eye(3), (2, 1))]
        # The last two weights govern stock rotation and translation.
        # Pull back toward the initial pose in the remaining degrees of freedom.
        sigma = np.repeat(np.r_[scale, stock], 3)
        prior = np.r_[(rot.inv() * rest).as_rotvec().ravel(), origin - pos]
        m = jac * sigma
        step = prior + sigma * (
            m.T @ np.linalg.solve(m @ m.T + np.eye(6) * 0.16, diff - jac @ prior)
        )
        step *= min(0.53, 0.28 / max(0.01, np.abs(step[:-3]).max()))
        for key, v in zip(
            keys, (rot * R.from_rotvec(step[:-3].reshape(-1, 3))).as_quat()
        ):
            if palms is not None and key[0] == weapon:
                continue
            tr[key][i] = v
        tr[keypos][i] += step[-3:] / px


def step(bank, c, a, tr, orig, gpu, donor):
    px = prop_scale(a, bank)
    n = len(c.extras["frames"])
    seq = STEPS[c.name]
    if n != len(seq):
        raise ValueError(c.name)
    for key in tr:
        if key[0].startswith(("LeftArm", "LeftShoulder", "LeftForeArm", "LeftHand")):
            tr[key][:n] = donor[key][0]
    for i, k in enumerate(seq):
        x, z, l, r = BOOTS[int(k)]
        place_boot(a, tr, i, "Right", [x, 0, z], px, [-1, -3, 3])
        place_boot(a, tr, i, "Left", [l, 0, r], px, [2, -3, 3])
    for i in range(n):
        grip(a, tr, i, px)
    solve(gpu, bank, c, a, tr, 20)
    for rep in range(3):
        if rep:
            solve(gpu, bank, c, a, tr, 8)
        for key, q in tr.items():
            if (
                key[0].endswith(("Arm", "Hand", "Shoulder", "neck"))
                and key[1] == "rotation"
            ):
                current = R.from_quat(q[:n])
                left = (
                    current.inv() * R.from_quat(q[[0] + list(range(n - 1))])
                ).as_rotvec()
                right = (
                    current.inv() * R.from_quat(q[list(range(1, n)) + [n - 1]])
                ).as_rotvec()
                q[:n] = (
                    current
                    * R.from_rotvec((0.18 if not rep else 0.12) * (left + right))
                ).as_quat()
        for i in range(n):
            grip(a, tr, i, px)
    for i, k in enumerate(seq):
        x, z, l, r = BOOTS[int(k)]
        for side, goal in (("Right", [x, 0, z]), ("Left", [l, 0, r])):
            if side == "Left" and i in ([1, 6, 8] if "Left" in c.name else [5, 8]):
                goal[1] = 2.55
            if side == "Right" and i in ([4, 7, 9] if "Left" in c.name else [2, 5]):
                goal[1] = 2.55
            place_boot(a, tr, i, side, goal, px)
    _crossbow(c.name, tr, n)


def copy(bank, c, a, tr, orig, poses):
    if len(c.extras["frames"]) != len(SOURCES[c.name]):
        raise ValueError(c.name)
    for i, (name, index) in enumerate(SOURCES[c.name]):
        for key in tr:
            tr[key][i] = poses[name][key][index]


def run(src, out):
    dst = out / src.name
    if src.resolve() == dst.resolve() or src.stem != "Crossbowman00":
        raise ValueError("Use a native Crossbowman00 bank and a separate output")
    ref, _ = subset(src, ("WaitingSword",))
    donor = tracks_for(
        ref, next(j for j in ref.a.animations if j.name == "WaitingSword")
    )
    with TemporaryDirectory() as tmp:
        first = Path(tmp) / src.name
        gpu = Renderer()
        try:
            refit(
                src, first, only=set(STEPS), hook=lambda *args: step(*args, gpu, donor)
            )
        finally:
            gpu.close()
        actor, _ = subset(first, tuple(STEPS))
        poses = {c.name: tracks_for(actor, c) for c in actor.a.animations}
        refit(src, dst, only=set(SOURCES), hook=lambda *args: copy(*args, poses))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    run(args.src, args.out)
