"""Fit a one-handed sword and heater shield with independent hand contacts."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation

from greatsword_hands import fit_grip
from halberd_hands import articulate, prop_scale
from hand_intersections import audit
from pixel_pose import _world
from repair_cast import refit
from shield_fit import GRIP

# In these actions a refitted shield can move beyond reach of the old wrist.
HELD = (
    "TransitionRaisingSword",
    "TransitionLoweringSword",
    "TransitionCharging",
    "StrikingRoundLeftSword",
    "StrikingSemiroundLeftSword",
    "BeingStunnedSword",
    "GettingFreeFromWasp",
    "ExtractingArrowSword",
    "RaisingShield",
    "LoweringShield",
    "ParryingShield",
    "WaitingShield",
    "WaitingSword",
    "StrikingRightSword",
    "ParryingSword",
    "WalkingSword",
    "WalkingAlerted",
    "WalkingUpright",
    "RunningUpright",
    "WaitingUpright",
)


def solve_arm(a, world, spans, edges, bind, px, side, spear, *, shield_grips=()):
    elbow, hand = a.names[side + "ForeArm"], a.names[side + "Hand"]
    prop = world[:, a.names["Sword" if side == "Right" else "Shield"]]
    E, W = [world[:, j, :3, 3] * px for j in (elbow, hand)]

    def normal(x):
        return x / np.linalg.norm(x, axis=1, keepdims=True).clip(1e-8)

    D = normal(prop[:, :3, 1])
    O = prop[:, :3, 3] * px
    if side == "Left":
        O = O + prop[:, :3, :3] @ GRIP
    P = W + normal(W - E) * 1.8
    distance = np.linalg.norm(P - O, axis=1)
    visible = np.linalg.norm(prop[:, :3, 1], axis=1) > 0.01
    held = visible & (distance < (7 if side == "Right" else 6))
    for name, span in spans.items():
        if side == "Left" and name in HELD:
            held[span] = True
        if name.startswith(
            (
                "BeingLifted",
                "BeingDropped",
                "BeingCarried",
                "BeingDead",
                "BeingUnconscious",
                "WakingUp",
                "DrinkingAle",
                "Hitting",
                "WriggleUnderNet",
                "Rolling",
                "BeingStrangled",
                "Placeholder",
            )
        ):
            held[span] = False
        if name.startswith("Dying"):
            held[span.start + 2 : span.stop] = False
        if side == "Left" and (name == "FallingBackSword" or name in shield_grips):
            held[span] = True
        if side == "Right" and name == "GettingFreeFromWasp":
            held[span] = False

    if (held & ~visible).any():
        raise ValueError(f"{side} cannot grip a hidden prop")
    board = (prop[:, :3, 3] * px, normal(prop[:, :3, 2])) if side == "Left" else None
    return fit_grip(
        a, world, edges, bind, px, side, spear, held, O, D, 0.0, board=board
    )


def extraction(bank, clip, actor, tracks, original):
    """Keep the arrow against the two successive contacts during the sweep."""
    n = len(clip.extras["frames"])
    if n != 8:
        raise ValueError("Unexpected shield extraction timing")
    px = prop_scale(actor, bank)
    world = _world(actor, tracks, n)
    # Keep the original shaft direction and release. The contact moves from
    # the sword hand to the shield side before the arrow drops to the ground.
    for k, joint, distance in ((1, "RightGrasp", 6), (2, "LeftGrasp", 1)):
        axis = Rotation.from_quat(tracks["ExtractionArrow", "rotation"][k]).as_matrix()[
            :, 1
        ]
        tracks["ExtractionArrow", "translation"][k] = (
            world[k, actor.names[joint], :3, 3] + distance * axis / px
        )


def run(src, dst):
    if src.stem != "Soldier A00" or src.resolve() == dst.resolve():
        raise ValueError("Use Soldier A00 and a separate output")
    dst.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        path = Path(tmp) / src.name
        articulate(src, path, solver=solve_arm, include_shoulder=True)
        if hits := audit(path):
            raise ValueError(f"Intersecting hands {hits[:5]}")
        result = path.parent / "native" / src.name
        result.parent.mkdir()
        refit(
            path, result, only={"ExtractingArrowSword"}, hook=extraction, isolated=True
        )
        result.replace(dst)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    args = p.parse_args()
    run(args.src, args.dst)
