"""Fit the Sheriff's hands to his belt and chin on the five relaxed idle tracks.

Run after the general motion pass. This writes a merge_poses patch for the
shared Sheriff design. It leaves weapon tracks and combat stances unchanged.
"""

import argparse
from pathlib import Path

import numpy as np

from armfit import arm_pose, fit

IDLE = (
    "WaitingUpright",
    "WaitingUprightBored",
    "WaitingUprightBoredRandom",
    "TransitionWaitingUprightBoredWaitingUpright",
    "TransitionWaitingUprightWaitingUprightBored",
)


def solve(m, M, bind, H, side, gesture):
    """Two-bone fit with an outward pole until the elbow swings forward."""
    sign = 1 if side == "Left" else -1
    hip = M[m.names["Hips"], :3, 3]
    face = M[m.names["Head"], :3, 3]
    belt = hip + H * np.array([sign * 0.128, 0.047, 0.064])
    positions = [
        belt,
        hip + H * np.array([-0.077, 0.081, 0.122]),
        hip + H * np.array([-0.025, 0.162, 0.14]),
        face + H * np.array([-0.028, -0.037, 0.073]),
    ]
    palm = positions[gesture]
    pole = np.array(
        [
            (sign, -0.56, -0.56, -0.24)[gesture],
            (-0.08, -0.32, -0.86, -1)[gesture],
            (-0.47, 0.1, 0.38, 0.95)[gesture],
        ]
    )
    return arm_pose(m, M, bind, H, side, palm, pole)


def pose_at(m, M, bind, H, name, k, count):
    random = name == "WaitingUprightBoredRandom"
    if random and count != 8:
        raise ValueError("Expected the eight-frame chin gesture")
    pose = solve(m, M, bind, H, "Left", 0)
    pose.update(solve(m, M, bind, H, "Right", min(k, 7 - k) if random else 0))
    return pose


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", type=Path, default=Path("refinement/new/models"))
    parser.add_argument("--out", type=Path, default=Path("sheriff"))
    args = parser.parse_args()
    if args.models.resolve() == (args.out / "models").resolve():
        parser.error("Use a separate output directory")
    fit(args.models, args.out, "Sherif", IDLE, "sheriff", pose_at)
