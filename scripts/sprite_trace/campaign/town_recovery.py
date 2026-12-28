"""Fit RobinTown's less common transitions, jumps, recoveries and sword grips."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

import town_blade
from archer_contacts import palm_positions
from carryfit import subset
from guard_bank import solve
from halberd import prop_scale
from hand_intersections import audit
from pixel_guard import rejected
from pixel_pose import _cross
from repair_cast import refit, tracks_for
from sequence_fit import descendants
from spatial_splat import Renderer
from stock_playback import world_matrices
from town_archery import reach

ACTIONS = {
    "ClimbingUpOnShoulders",
    "ExecutingSword",
    "JumpingDown",
    "JumpingLongSword",
    "JumpingUp",
    "StandingUpBow",
    "StrikingLowRightSmalltalk",
    "TransitionClimbingLadderUpWaitingCrouched",
    "TransitionClimbingWallDownWaitingUpright",
    "TransitionClimbingWallUpWaitingCrouchedCrenel",
    "TransitionWaitingCrouchedClimbingWallDownCrenel",
    "TransitionWaitingCrouchedJumpingDown",
    "TransitionWaitingSwordJumpingLongSword",
    "TransitionWaitingUprightClimbingLadderUp",
    "TransitionWaitingUprightJumpingUp",
}


def preserve_wrists(a, tr, orig, px):
    """Match the neighboring poses while fitting a single airborne frame."""
    base = world_matrices(a, orig)[0]
    trial = {key: v.copy() for key, v in tr.items()}
    for side in ("Right", "Left"):
        keys = [(side + n, "rotation") for n in ("Shoulder", "Arm", "ForeArm")]
        target = base[a.names[side + "Hand"], :3, 3]

        def err(t, keys=keys, side=side, target=target):
            for key, rot in zip(keys, t.reshape(3, 3)):
                tr[key][0] = (
                    Rotation.from_rotvec(rot) * Rotation.from_quat(trial[key][0])
                ).as_quat()
            goal = world_matrices(a, tr)[0, a.names[side + "Hand"], :3, 3]
            return np.r_[t, (goal - target) * px * 2]

        for key in keys:
            tr[key] = tr[key].astype(float)
        x = least_squares(err, np.zeros(9), jac="3-point").x
        err(x)


def airborne(gpu, b, c, a, tr, orig, px):
    """Project the pose update into the null space of the two wrist constraints."""
    wrists = [a.names[s + "Hand"] for s in ("Left", "Right")]

    def restrict(n, joints, d):
        m = world_matrices(a, tr)[0]
        u = m[wrists, :3, 3]
        rows = []
        for j, s in enumerate(joints):
            allowed = set(descendants(a, a.names[s]))
            p = m[a.names[s], :3, 3]
            rows.append(
                np.hstack(
                    [
                        _cross((q - p) * px) if h in allowed else np.zeros((3, 3))
                        for h, q in zip(wrists, u)
                    ]
                )
            )
        J = np.vstack(rows)
        x = d[0, :-1].ravel()
        x -= J @ np.linalg.pinv(J) @ x
        for j, s in enumerate(joints):
            if s.endswith("Leg"):
                d[:, j] *= 0.45

    solve(gpu, b, c, a, tr, 12, restrict=restrict, mobile=True)
    if c.name == "JumpingDown":
        before = world_matrices(a, tr)[0, a.names["Hips"], :3, 3]
        k = "Hips", "translation"
        tr[k] = orig[k] + 0.45 * (tr[k] - orig[k])
        shift = world_matrices(a, tr)[0, a.names["Hips"], :3, 3] - before
        for key in tr:
            if key[1] == "translation" and key != k:
                tr[key] = tr[key] + shift
        key = "LeftArm", "rotation"
        shoulder = "LeftShoulder", "rotation"
        adjust = Rotation.from_quat(tr[key]) * Rotation.from_quat(orig[key]).inv()
        tr[shoulder] = (Rotation.from_quat(tr[shoulder]) * adjust).as_quat()
        tr[key] = orig[key]


def recover(gpu, b, c, a, tr, source, target, px):
    """Use the unarmed roll and ready stance where the sprites share poses."""
    orig = {k: v.copy() for k, v in tr.items()}
    for key in tr:
        if key in source and not key[0].startswith(
            ("Left", "Bow", "Upper string", "Lower string")
        ):
            tr[key][1:6] = source[key][1:6]
        if key in target:
            tr[key][6:] = target[key][0]
    for n in ("Bow", "Upper string", "Lower string"):
        for t in ("rotation", "translation", "scale"):
            if (n, t) in tr:
                tr[n, t][6] = orig[n, t][6]

    def clamp():
        for key, v in tr.items():
            if (
                key[1] != "rotation"
                or key[0] not in a.names
                or key[0]
                in (
                    "Bow",
                    "Sword",
                    "Upper string",
                    "Lower string",
                    "Quiver",
                    "Scabbard",
                )
            ):
                continue
            for i in range(1, 10):
                prev = Rotation.from_quat(v[i - 1])
                axis = (Rotation.from_quat(v[i]) * prev.inv()).as_rotvec()
                if np.linalg.norm(axis) > 1.78:
                    v[i] = (
                        Rotation.from_rotvec(axis / np.linalg.norm(axis) * 1.78) * prev
                    ).as_quat()

    def hold():
        w = world_matrices(a, tr)
        offset = w[:, a.names["LeftGrasp"], :3, 3] - tr["Bow", "translation"]

        for name in ("Bow", "Upper string", "Lower string"):
            tr[name, "translation"] += offset

    for i in range(4):
        clamp()
        reach(a, world_matrices(a, tr)[6], tr, 6, px, "Left", np.array([-6, 43, 9]))
        hold()
        solve(gpu, b, c, a, tr, 6, upper_only=False)
    clamp()
    hold()


def balance(src, dst):
    a, _ = subset(src, ("",))
    px = prop_scale(a, src.stem)

    def pose(n):
        return tracks_for(a, next(c for c in a.a.animations if c.name == n))

    source = pose("StandingUp")
    target = pose("TransitionLoadingBow")
    ref = pose("AimingWithBowAnonymous")
    gpu = Renderer()

    def step(b, c, a, tr, orig):
        if c.name in ("JumpingDown", "JumpingLongSword"):
            airborne(gpu, b, c, a, tr, orig, px)
            return
        if c.name not in ("ExecutingSword", "StandingUpBow"):
            solve(
                gpu,
                b,
                c,
                a,
                tr,
                10,
                upper_only=True,
                lock_ends=c.name.startswith("Transition")
                and len(c.extras["frames"]) > 2,
            )
            if c.name == "JumpingUp":
                preserve_wrists(a, tr, orig, px)
            elif c.name == "StrikingLowRightSmalltalk":
                tr["Sword", "translation"] = orig["Sword", "translation"]
            return

        def restrict(n, joints, d):
            for j, s in enumerate(joints):
                if n == "ExecutingSword" and s.startswith("Right"):
                    d[:, j] *= 0.25

        solve(
            gpu,
            b,
            c,
            a,
            tr,
            16,
            restrict=restrict,
            upper_only=True,
            lock_ends=c.name.startswith("Transition") and len(c.extras["frames"]) > 2,
        )
        if c.name.startswith(("Striking", "Executing")):
            w = world_matrices(a, tr)
            for k, m in enumerate(w[:-1]):
                S = m[a.names["Sword"]]
                if not S[:3, :3].any():
                    continue
                goal = orig["Sword", "translation"][k] * px
                reach(a, m, tr, k, px, "Right", goal)
            tr["Sword", "translation"][:-1] = palm_positions(
                world_matrices(a, tr)[:-1], a.names, "Right"
            )
        if c.name == "StandingUpBow":
            w = world_matrices(a, tr)
            for k, m in enumerate(w[:-1]):
                belt = m[a.names["Scabbard"], :3, 3] - m[a.names["Hips"], :3, 3]
                step = belt * (0.226 / np.linalg.norm(belt) - 1)
                for s in ("Sword", "Scabbard"):
                    tr[s, "translation"][k] += step

            w = world_matrices(a, tr)
            offset = w[:, a.names["LeftGrasp"], :3, 3] - tr["Bow", "translation"]
            for name in ("Bow", "Upper string", "Lower string"):
                tr[name, "translation"] += offset
            for key in ref:
                if key[0].startswith("LeftCurl"):
                    tr[key] = np.tile(ref[key][0], (len(w), 1))
            recover(gpu, b, c, a, tr, source, target, px)

    try:
        refit(src, dst, only=ACTIONS, hook=step)
    finally:
        gpu.close()


def refine(src, dst, installed):
    if (
        src.name != "RobinTown.glb"
        or dst.name != src.name
        or dst.resolve() in (src.resolve(), installed.resolve())
    ):
        raise ValueError("Provide separate RobinTown.glb files")
    with TemporaryDirectory() as temp:
        base = Path(temp)
        mid = base / "pose" / src.name
        armed = base / "armed" / src.name
        result = base / "draw" / src.name
        balance(src, mid)
        town_blade.refine(mid, armed, installed)
        town_blade.draw(armed, result)
        bad = rejected(src.stem, installed, result)
        if bad:
            raise ValueError(bad)
        hits = audit(result)
        if hits:
            raise ValueError(hits[:12])
        dst.parent.mkdir(exist_ok=True, parents=True)
        dst.write_bytes(result.read_bytes())


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    p.add_argument("installed", type=Path)
    args = p.parse_args()
    refine(args.src, args.dst, args.installed)
