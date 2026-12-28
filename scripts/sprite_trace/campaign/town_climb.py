"""Recover RobinTown's wall and ladder transitions across sixteen directions."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation

from carryfit import subset
from guard_bank import solve
from halberd import prop_scale
from hand_intersections import audit
from pixel_guard import rejected
from precision_feet import _place
from repair_cast import refit
from spatial_splat import Renderer
from stock_playback import world_matrices
from town_archery import reach

CRENEL = "TransitionClimbingWallUpWaitingCrouchedCrenel"
DESCENT = "TransitionWaitingCrouchedClimbingWallDownCrenel"
PIN_START = {
    CRENEL,
    DESCENT,
    "TransitionClimbingWallUpWaitingCrouched",
    "TransitionClimbingLadderUpWaitingCrouched",
    "TransitionClimbingLadderDownWaitingUpright",
}
PIN_END = {DESCENT, "TransitionWaitingCrouchedClimbingWallDown"}
PROPS = {"Sword", "Bow", "Scabbard", "Quiver", "Upper string", "Lower string", "Arrow"}


def limit(q, first, last, radians, source=None, rounds=6):
    """Redistribute excess joint rotation inside a span while keeping its ends."""
    for _ in range(rounds):
        for i in range(first + 1, last + 1):
            L, R = Rotation.from_quat(q[i - 1 : i + 1])
            angle = radians
            if source is not None:
                before, after = Rotation.from_quat(source[i - 1 : i + 1])
                angle = max((before.inv() * after).magnitude(), angle)
            delta = (L.inv() * R).as_rotvec()
            if np.linalg.norm(delta) <= angle:
                continue
            adjust = delta * (1 - angle / np.linalg.norm(delta))
            f = 0 if i == first + 1 else 1 if i == last else 0.5
            q[i - 1] = (L * Rotation.from_rotvec(f * adjust)).as_quat()
            q[i] = (R * Rotation.from_rotvec((f - 1) * adjust)).as_quat()


def constrain(name, n, tr, orig):
    for key, v in tr.items():
        if name in PIN_START:
            v[0] = orig[key][0]
        if name in PIN_END:
            v[n - 1] = orig[key][n - 1]
        if key[1] == "rotation" and key[0] not in PROPS:
            limit(v, 0, n - 1, 1.65, orig[key])


# Triangulated glove centers, left then right, as the legs cross the parapet.
goals = [
    [[13, 5, 0], [-7, 4, 0]],
    [[8, 23, 1], [-12, 39, 8]],
    [[6, 29, 6], [-6, 48, 24]],
    [[6, 24, 6], [-6, 46, 24]],
    [[7, 17, -14], [-10, 41, 20]],
    [[12, 14, 0], [-13, 26, 19]],
]


def climb(gpu, b, c, a, tr, orig):
    px = prop_scale(a, b)

    def fit():
        w = world_matrices(a, tr)
        for k, pos in enumerate(goals, 3):
            for side, p in zip(("Left", "Right"), pos):
                reach(a, w[k], tr, k, px, side, np.array(p))
        for k, pos in [
            (4, [[-4, 5, -20], [-20, 22, -4]]),
            (6, [[-18, 28, 10], [-16, 16, 6]]),
        ]:
            for side, p in zip(("Right", "Left"), pos):
                delta = np.array(p) / px - w[k, a.names[side + "Foot"], :3, 3]
                for key, val in _place(a, w[k], side + "ToeBase", delta).items():
                    tr[key][k] = val

    def cap():
        for key, v in tr.items():
            if key[1] != "rotation" or not key[0].endswith(
                ("Arm", "Shoulder", "Leg", "Foot")
            ):
                continue
            limit(v, 2, 9, 1.84, rounds=10)

    for _ in range(3):
        fit()
        cap()
        solve(gpu, b, c, a, tr, 8, mobile=True, lock_ends=True)
    w = world_matrices(a, tr)
    reach(a, w[4], tr, 4, px, "Right", np.array([-13, 37, 8]))
    cap()


def refine(src, dst, installed):
    if (
        src.name != "RobinTown.glb"
        or dst.name != src.name
        or dst.resolve() in (src.resolve(), installed.resolve())
    ):
        raise ValueError("Provide separate RobinTown.glb files")
    a, _ = subset(src, ("",))
    actions = {
        c.name
        for c in a.a.animations
        if c.name.startswith("Transition") and "Climbing" in c.name
    }
    gpu = Renderer()

    def move(b, c, a, tr, orig):
        solve(gpu, b, c, a, tr, 18, mobile=True)
        constrain(c.name, len(c.extras["frames"]), tr, orig)

    try:
        with TemporaryDirectory() as temp:
            path = Path(temp)
            mid = path / "balance" / src.name
            result = path / "reach" / src.name
            refit(src, mid, only=actions, hook=move)
            refit(mid, result, only={CRENEL}, hook=lambda *args: climb(gpu, *args))
            bad = rejected(src.stem, installed, result)
            if bad:
                raise ValueError(bad)
            hits = audit(result)
            if hits:
                raise ValueError(hits[:12])
            dst.parent.mkdir(exist_ok=True, parents=True)
            dst.write_bytes(result.read_bytes())
    finally:
        gpu.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    p.add_argument("installed", type=Path)
    args = p.parse_args()
    refine(args.src, args.dst, args.installed)
