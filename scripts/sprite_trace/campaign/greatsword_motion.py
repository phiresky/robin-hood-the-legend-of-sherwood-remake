"""Trace the sword, punch and free hand, then recover motion from screened-out clips."""

import argparse
import json
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

from armfit import align, unit
from carryfit import subset
from guard_bank import solve
from precision_feet import _place, world
from repair_cast import refit, tracks_for
from repair_mounted import _dimensions, _hand
from spatial_splat import Renderer


def untwist(a, c, tr, sides):
    """Redistribute upper-arm twist without moving either elbow or wrist."""
    n = len(c.extras["frames"])
    for side in sides:
        U, F = [tr[side + node, "rotation"][:n] for node in ("Arm", "ForeArm")]
        u, f = map(Rotation.from_quat, (U, F))
        axis = unit(np.array(a.nodes[a.names[side + "ForeArm"]].translation))

        def pair(x, axis=axis, u=u, f=f):
            twist = Rotation.from_rotvec(x[:, None] * axis)
            return u * twist, twist.inv() * f

        def err(x, pair=pair):
            turns = [(q[:-1].inv() * q[1:]).magnitude() for q in pair(x)]
            return np.concatenate(
                [x * 0.25, *turns, np.maximum(np.concatenate(turns) - 1.4, 0) * 5]
            )

        x = least_squares(err, np.zeros(n), max_nfev=32).x
        for dst, rot in zip([U, F], pair(x)):
            dst[:] = rot.as_quat()


def recoil(bank, c, a, tr, orig, *, gpu):
    bind, h, px = _dimensions(a, bank)
    trace = [
        ([-12, 22, -4], [15, 33, 27], [19, 27, -4]),
        ([-4, 25, 11], [27, 48, 7], [12, 21, -20]),
        ([4, 31, 14], [18, 57, -4], [3, 18, -23]),
        ([-4, 25, 11], [27, 48, 7], [12, 21, -20]),
        ([-12, 22, -4], [15, 33, 27], [19, 27, -4]),
        ([-8, 21, 11], [13, 56, 23], [6, 42, 7]),
        ([-8, 21, 11], [8, 60, 25], [8, 43, 11]),
        ([-8, 21, 11], [3, 62, 20], [13, 45, 19]),
        ([-9, 23, 10], [18, 49, 12], [18, 35, 17]),
    ]
    # Right palm, blade tip and free palm in native pixel units.
    for k, (right, tip, left) in enumerate(trace):
        D = unit(np.subtract(tip, right))
        old = Rotation.from_quat(tr["Sword", "rotation"][k]).as_matrix()
        tr["Sword", "rotation"][k] = Rotation.from_matrix(
            align(old[:, 1], D) @ old
        ).as_quat()
        tr["Sword", "translation"][k] = (np.array(right) + D * 3.2) / px
        tr["Sword", "scale"][k, 1] = np.clip(
            np.linalg.norm(np.subtract(tip, right)) / 38.2, 0.96, 1.14
        )
        for side, xyz in [("Right", right), ("Left", left)]:
            _hand(a, bind, world(a, tr, k), h, tr, k, side, np.array(xyz) / px)
    solve(gpu, bank, c, a, tr, 10, mobile=True)
    untwist(a, c, tr, ("Right", "Left"))


def swat(bank, c, a, tr, orig, *, gpu):
    bind, h, px = _dimensions(a, bank)
    for k, target in enumerate(
        [
            (-3, 30, 3),
            (-7, 40, -2),
            (-5, 47, -8),
            (-12, 39, -4),
            (-16, 30, 1),
            (-9, 29, 6),
        ]
    ):
        _hand(a, bind, world(a, tr, k), h, tr, k, "Right", np.array(target) / px)
    solve(gpu, bank, c, a, tr, 8, mobile=True)
    untwist(a, c, tr, ("Right",))


def punch(bank, c, a, tr, orig, *, gpu):
    bind, h, px = _dimensions(a, bank)
    trace = [
        ([-11, 35, 15], [-12, 70, 7], [-7, 29, 1]),
        ([-10, 35, 17], [-14, 68, -1], [-5, 29, -1]),
        ([-8, 33, 15], [-18, 58, -15], [-10, 32, -1]),
        ([13, 27, 3], [9, 55, 24], [0, 41, 37]),
        ([13, 27, 3], [9, 55, 24], [0, 41, 37]),
        ([12, 28, 14], [-7, 53, 24], [0, 33, 27]),
        ([-6, 34, 15], [-6, 68, 10], [-5, 31, 13]),
        ([-1, 34, 15], [-2, 68, 14], [-2, 30, 14]),
    ]
    # The two contact frames show the same outstretched fist.
    for v in tr.values():
        v[3] = v[4]
    # Left-hand sword center, blade tip and punching hand.
    for k, (center, tip, right) in enumerate(trace):
        D = unit(np.subtract(tip, center))
        tr["Sword", "rotation"][k] = Rotation.from_matrix(align([0, 1, 0], D)).as_quat()
        tr["Sword", "translation"][k] = np.array(center) / px
        tr["Sword", "scale"][k, 1] = 1.0
        for side, xyz in [("Right", right), ("Left", np.array(center) + 3 * D)]:
            _hand(a, bind, world(a, tr, k), h, tr, k, side, np.array(xyz) / px)
    solve(gpu, bank, c, a, tr, 14, mobile=True)
    untwist(a, c, tr, ("Right", "Left"))


def recover(src, dst, work):
    donor = work / "late" / src.name
    actions = set(json.loads(donor.with_suffix(".json").read_text())) - set(
        json.loads((work / "screened" / src.name).with_suffix(".choices").read_text())
    )
    actions -= {"Hitting", "GettingFreeFromWasp"}
    actions.update(
        [
            "TransitionRunningUprightWaitingUpright",
            "TransitionWalkingUprightRunningUpright",
            "TransitionRunningUprightWalkingUpright",
        ]
    )
    a, _ = subset(donor, tuple(actions))
    donors = {c.name: tracks_for(a, c) for c in a.a.animations if c.name in actions}

    def step(bank, c, a, tr, orig):
        n = len(c.extras["frames"])
        for key, v in tr.items():
            name, kind = key
            t = np.full(len(v), 0.83)
            if c.name.startswith("Transition") or c.name.startswith("Climbing"):
                t[0] = t[n - 1] = 0.0 if "Ladder" in c.name else 0.17
            if "Ladder" in c.name and n == 2:
                t[0 if "WaitingUprightClimbing" in c.name else 1] = 0.61
            leg = name.endswith(("Leg", "Foot", "ToeBase")) or name == "Hips"
            if leg and c.name.startswith(
                (
                    "Standing",
                    "TransitionWaitingUprightClimbing",
                    "TransitionClimbingLadderDownWaiting",
                )
            ):
                t *= 0.34
            if c.name == "StandingUpSword":
                t[:] = 0.83
            if (
                "Crouched" in c.name
                and name.startswith(("Left", "Right"))
                and name.endswith(("Shoulder", "ForeArm", "Arm", "Hand"))
            ):
                t *= 0.55
            if name.endswith(("Arm", "Hand", "Shoulder")):
                t *= 0.82
            d = donors[c.name][key]
            if kind == "rotation":
                u = Rotation.from_quat(v)
                v[:] = (
                    u
                    * Rotation.from_rotvec(
                        t[:, None] * (u.inv() * Rotation.from_quat(d)).as_rotvec()
                    )
                ).as_quat()
            else:
                v[:] += t[:, None] * (d - v)
        if c.name == "StandingUpSword":
            # Restore the planted toes after blending the hip and knee tracks.
            for k in range(n):
                before = world(a, orig, k)
                for foot in ["LeftToeBase", "RightToeBase"]:
                    m = world(a, tr, k)
                    i = a.names[foot]
                    delta = (before[i, :3, 3] - m[i, :3, 3]) * 0.9
                    if foot == "LeftToeBase" and k in (2, 3, 4):
                        delta[2] = [18.5, 9.4, 0.8][k - 2] / 32.02247 - m[i, 2, 3]
                    for channel, x in _place(a, m, foot, delta).items():
                        tr[channel][k] = x

    refit(src, dst, only=actions, hook=step)


def run(work):
    src = work / "passengers" / "Soldier B00.glb"
    gpu = Renderer()
    with TemporaryDirectory() as temp:
        try:
            for fn, actions in [
                (recoil, {"ExtractingArrowSword", "ExtractingArrowUpright"}),
                (swat, {"GettingFreeFromWasp"}),
                (punch, {"Hitting"}),
            ]:
                dst = Path(temp) / fn.__name__ / src.name
                dst.parent.mkdir()
                refit(src, dst, only=actions, hook=partial(fn, gpu=gpu), isolated=True)
                src = dst
        finally:
            gpu.close()
        recover(src, work / "motion" / src.name, work)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("work", type=Path)
    run(p.parse_args().work)
