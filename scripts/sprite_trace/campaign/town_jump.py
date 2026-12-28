"""Fit RobinTown's vertical jumps and bound hand travel at takeoff and landing."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

from carryfit import subset
from guard_bank import solve
from halberd import prop_scale
from repair_cast import refit, tracks_for
from spatial_splat import Renderer
from stock_playback import world_matrices

# Wrist displacement limits in sprite pixels, relative to the hips and in
# world space. The shoulder boost includes the vertical lift of the helper.
BOUNDS = {
    "TransitionWaitingUprightJumpingUp": (16.1, 25.3),
    "TransitionWaitingOnShouldersJumpingUp": (16.1, 52),
    "TransitionWaitingCrouchedJumpingDown": (17.6, 18.6),
    "TransitionJumpingDownWaitingCrouched": (23.3, 38),
}
ACTIONS = set(BOUNDS) | {
    "JumpingDown",
    "JumpingUp",
    "TransitionJumpingUpWaitingCrouched",
}


def adjust(b, c, a, tr, poses):
    ref = poses["JumpingUp" if c.name.endswith("JumpingUp") else "JumpingDown"]
    k = 0 if c.name.startswith("TransitionJumpingDown") else -2
    px = prop_scale(a, b)
    M = world_matrices(a, tr)[k]
    H = world_matrices(a, ref)[0]
    hip = a.names["Hips"]
    bound = BOUNDS[c.name]
    for side in ["Left", "Right"]:
        join_arm(a, tr, ref, k, M, H, hip, bound, px, side)


def join_arm(a, tr, ref, k, M, H, hip, bound, px, side):
    """Apply the smallest local arm rotations that satisfy both seam limits."""
    nodes = [side + n for n in ("Shoulder", "Arm", "ForeArm", "Hand")]
    ids = [a.names[n] for n in nodes]
    origin = M[ids[0], :3, 3] * px
    target = H[ids[-1], :3, 3] * px
    shift = (M[hip, :3, 3] - H[hip, :3, 3]) * px
    basis = M[ids[:-1], :3, :3]
    dirs = np.linalg.solve(basis, np.diff(M[ids, :3, 3], axis=0)[..., None]) * px

    def spatial(x):
        r = Rotation.from_rotvec(x.reshape(3, 3)).as_matrix()
        U = basis[0] @ r[0]
        V = U @ np.linalg.solve(basis[0], basis[1]) @ r[1]
        W = V @ np.linalg.solve(basis[1], basis[2]) @ r[2]
        delta = origin + (np.array([U, V, W]) @ dirs).sum(0).ravel() - target
        return np.r_[
            x,
            4 * max(0, np.linalg.norm(delta - shift) - bound[0]),
            4 * max(0, np.linalg.norm(delta) - bound[1]),
        ]

    prior = Rotation.from_quat([tr[n, "rotation"][k] for n in nodes[:3]])
    goal = Rotation.from_quat([ref[n, "rotation"][0] for n in nodes[:3]])

    def loss(x):
        angles = (
            goal.inv() * prior * Rotation.from_rotvec(x.reshape(3, 3))
        ).magnitude()
        return np.r_[spatial(x), 15 * np.maximum(angles - 1.65, 0)]

    result = least_squares(loss, np.zeros(9), max_nfev=90)
    for node, turn in zip(nodes[:3], result.x.reshape(3, 3), strict=True):
        q = tr[node, "rotation"]
        q[k] = (Rotation.from_quat(q[k]) * Rotation.from_rotvec(turn)).as_quat()


def refine(src, dst):
    if src.name != "RobinTown.glb" or src.resolve() == dst.resolve():
        raise ValueError("Provide RobinTown.glb and a separate output")
    dst.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory() as tmp:
        base = Path(tmp) / src.name
        gpu = Renderer()

        def step(b, c, a, tr, orig):
            solve(gpu, b, c, a, tr, 42, mobile=True)

        try:
            refit(src, base, only=ACTIONS, hook=step)
        finally:
            gpu.close()
        actor, _ = subset(base, ("JumpingUp", "JumpingDown"))
        poses = {
            c.name: tracks_for(actor, c)
            for c in actor.a.animations
            if c.name in ("JumpingUp", "JumpingDown")
        }

        def join(b, c, a, tr, orig):
            if c.name in BOUNDS:
                adjust(b, c, a, tr, poses)

        refit(base, dst, only=ACTIONS, hook=join)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    args = parser.parse_args()
    refine(args.src, args.dst)
