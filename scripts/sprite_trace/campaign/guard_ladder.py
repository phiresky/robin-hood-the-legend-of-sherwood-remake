"""Fit Guard B's ladder transitions, climbing cycles and adjoining idle pose."""

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

from armfit import unit
from carryfit import subset
from guard_bank import solve
from guard_parry import tighten
from guard_turn import DESCENT, LADDER, grip
from pixel_guard import LADDER_EXIT
from precision_feet import place_boot
from repair_cast import refit, tracks_for
from repair_mounted import _dimensions

EXIT = "TransitionClimbingLadderUpWaitingCrouched"


def fit_ladder(src, dest, gpu):
    names = {
        LADDER,
        LADDER_EXIT,
        EXIT,
        DESCENT,
        "ClimbingLadderUp",
        "ClimbingLadderDown",
        "ClimbingLadderUpAlerted",
        "ClimbingLadderDownAlerted",
        "WaitingUpright",
        "TransitionWaitingUprightClimbingLadderUp",
        "TransitionWaitingUprightClimbingLadderUpAlerted",
        "TransitionClimbingLadderDownWaitingUpright",
        "TransitionClimbingLadderDownWaitingUprightAlerted",
    }
    a, _ = subset(src, ("WaitingAlerted", "WaitingUpright", LADDER, DESCENT))
    donors = {c.name: tracks_for(a, c) for c in a.a.animations}

    def step(bank, c, a, tr, orig):
        n = len(c.extras["frames"])
        dims = _dimensions(a, bank)
        end = 0 if c.name.startswith("TransitionWaiting") else n - 1
        alert = c.name.endswith("Alerted")

        def copy(dst, src, k):
            for key in tr:
                if key in donors[src]:
                    tr[key][dst] = donors[src][key][k]

        if c.name.startswith("Transition"):
            copy(end, "WaitingAlerted" if alert else "WaitingUpright", 0)
        # Seven ascent poses exactly reverse the descent sprites.
        if c.name in (LADDER_EXIT, EXIT):
            for i in range(7):
                copy(i, LADDER, 7 - i)
        solve(gpu, bank, c, a, tr, 22)
        # Blend back toward the standing thigh before aiming the raised boot
        # at the first rung. Keep the same foot placement when dismounting.
        if n == 2 and not alert:
            key = ("LeftUpLeg", "rotation")
            q = Rotation.from_quat(tr[key][:2])
            delta = (q[1 - end].inv() * q[end]).as_rotvec()
            tr[key][1 - end] = (
                q[1 - end] * Rotation.from_rotvec(delta * 0.08)
            ).as_quat()
        if n == 2:
            place_boot(a, tr, 1 - end, "Left", [5, 15, 12], dims[2], None)
        # A two-handed alert stance turns into a left-handed hold. Keep
        # both physical ends on the same path in the reverse clip.
        if c.name in (LADDER, LADDER_EXIT):
            for i in range(3):
                j = i if end == 0 else end - i
                for key in tr:
                    if key[0] == "Pole":
                        tr[key][j] = donors[LADDER][key][i]
            grip(a, tr, end, dims, -9, 7)
        for k in range(n):
            hands = (
                ["Left", "Right"]
                if alert and k == end and not c.name.startswith("Climbing")
                else ["Left"]
            )
            for _ in range(4):
                tighten(a, tr, k, dims[2], hands)

    refit(src, dest, only=names, hook=step)


def settle_idle(src, dest):
    """Reduce elbow twist against both combat transitions without moving the fingers."""

    def fit(bank, c, a, tr, orig):
        n = len(c.extras["frames"])
        bind = a.transforms()
        keys = [("Left" + bone, "rotation") for bone in ("Arm", "ForeArm", "Hand")]

        def axis(k):
            x, y = [bind[a.names[key[0]]] for key in keys[k : k + 2]]
            return unit(np.linalg.solve(x[:3, :3], y[:3, 3] - x[:3, 3]))

        u, v = axis(0), axis(1)
        q, r, s = [Rotation.from_quat(tr[key][:n]) for key in keys]

        def pose(x):
            a, b = Rotation.from_rotvec([u * x[0], v * x[1]])
            return q * a, a.inv() * r * b, b.inv() * s

        def edge(name, k):
            donor = tracks_for(
                a, next(clip for clip in a.a.animations if clip.name == name)
            )
            return Rotation.from_quat([donor[key][k] for key in keys])

        start = edge("TransitionLoweringSword", 3)
        end = edge("TransitionRaisingSword", 0)

        def loss(x):
            rot = pose(x)
            delta = np.concatenate(
                [
                    (
                        other.inv() * Rotation.from_quat([j[i].as_quat() for j in rot])
                    ).magnitude()
                    for other, i in [(start, 0), (end, -1)]
                ]
            )
            return np.r_[x, 6 * np.maximum(0, delta - np.deg2rad(125))]

        opt = least_squares(loss, [0.0, 0.0], bounds=(-0.6, 0.6))
        if not opt.success:
            raise ValueError(opt.message)
        for key, rot in zip(keys, pose(opt.x)):
            tr[key][:n] = rot.as_quat()

    refit(src, dest, only={"WaitingUpright"}, hook=fit)
