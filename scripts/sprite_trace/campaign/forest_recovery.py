"""Fit forest Robin's climbing, jumping, carry and recovery poses."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation

from carryfit import subset
from fidelity import embedded_frames
from forest_playback import resolve
from forest_staff import hold
from guard_bank import solve
from halberd_hands import prop_scale
from lift_john import PHASES
from pixel_guard import rejected
from precision_feet import _place
from repair_cast import refit, tracks_for
from spatial_lift import check_reverse
from spatial_splat import Renderer
from stock_lift import KEYS
from stock_playback import world_matrices

JUMPS = {"JumpingUp", "JumpingDown", "JumpingLong"}
BOW = {"TransitionUnequipBow", "ExtractingArrowBow"}
ENTRY = {
    "TransitionWaitingUprightClimbingWallUp",
    "TransitionWaitingUprightJumpingLong",
}
ACTIONS = (
    JUMPS
    | BOW
    | ENTRY
    | {
        "ClimbingDownFromShoulders",
        "ClimbingLadderDown",
        "ClimbingLadderUp",
        "ClimbingWallDown",
        "ClimbingWallUp",
        "ExecutingSword",
        "ExtractingArrowSword",
        "FallingInHole",
        "StrikingLeftSmalltalk",
        "StrikingRightSmalltalk",
        "TransitionClimbingLadderDownWaitingUpright",
        "TransitionCrouchingUp",
        "TransitionWaitingCapeWaitingUpright",
        "TransitionWaitingHiddenWaitingUpright",
        "TransitionWaitingUprightClimbingLadderUp",
        "TransitionWalkingUprightWalkingCrouched",
    }
)
PROPS = {"Bow", "ExtractionArrow", "Top string", "Bottom string", "Staff"}


def blend(tr, orig, t):
    for key in tr:
        if key[1] == "rotation":
            base = Rotation.from_quat(orig[key])
            tr[key][:] = (
                base * ((base.inv() * Rotation.from_quat(tr[key])) ** t)
            ).as_quat()
        else:
            tr[key][:] = orig[key] + t * (tr[key] - orig[key])


def limit(tr, orig):
    """Reduce turns that approach a half revolution between consecutive keys."""
    for key, v in tr.items():
        if key[1] != "rotation" or key[0] in PROPS:
            continue
        for _ in range(10):
            q = Rotation.from_quat(v[:-1])
            mag = np.degrees((q[:-1].inv() * q[1:]).magnitude())
            if mag.max(initial=0) < 147:
                break
            j = mag.argmax()
            origq = Rotation.from_quat(orig[key][j : j + 2])
            v[j : j + 2] = (origq * ((origq.inv() * q[j : j + 2]) ** 0.72)).as_quat()


def plant(a, tr, w):
    updated = world_matrices(a, tr)[:-1]
    for side in ["Left", "Right"]:
        foot = side + "ToeBase"
        i = a.names[foot]
        for k, m in enumerate(updated):
            delta = w[k, i, :3, 3] - m[i, :3, 3]
            for key, q in _place(a, m, foot, delta).items():
                tr[key][k] = q


def step(gpu, b, c, a, tr, orig):
    n = len(c.extras["frames"])
    w = world_matrices(a, orig)[:-1]
    px = prop_scale(a, b)
    arrow = c.name == "ExtractingArrowSword"
    jump = c.name in JUMPS
    solve(
        gpu,
        b,
        c,
        a,
        tr,
        10 if jump else 20 if arrow else 22,
        upper_only=jump,
        mobile=True,
        toe_weight=100000,
        lock_ends=n >= 3,
    )
    if arrow or c.name == "TransitionUnequipBow":
        plant(a, tr, w)
    if jump or arrow or c.name == "ExtractingArrowBow":
        for key in tr:
            if key[0] in PROPS:
                tr[key][:] = orig[key]
        hold(a, tr, w, px, ["Left", "Right"])
    if c.name in ENTRY:
        for key in tr:
            tr[key][0] = orig[key][0]
        if c.name.endswith("JumpingLong"):
            blend(tr, orig, 0.3)
        for key in tr:
            if key[0] == "Hips" or key[0].endswith(("Foot", "Leg", "ToeBase")):
                tr[key][:] = orig[key]
        hold(a, tr, w, px, ["Left", "Right"])
    if not (jump or arrow):
        limit(tr, orig)
    if c.name == "ExecutingSword":
        # The impact image repeats. Keep a single pose through the hold.
        for key in tr:
            tr[key][10] = tr[key][9]
        target = world_matrices(a, tr)[:-1]
        m = target[7, a.names["Staff"]]
        for side in ("Right", "Left"):
            h = a.names[side + "Hand"]
            axis = m[:3, 1]
            offset = target[7, h, :3, 3] - m[:3, 3]
            target[7, h, :3, 3] -= 0.16 * (offset - axis * (offset @ axis))
        hold(a, tr, target, px, ["Left", "Right"])
    if c.name == "FallingInHole":
        blend(tr, orig, 0.53)
    resolve(b, c, a, tr, orig)


def refine(src, dst, reference):
    if src.name != "RobinHood.glb" or dst.resolve() in (
        src.resolve(),
        reference.resolve(),
    ):
        raise ValueError("Provide native forest Robin and a separate output")
    dst.parent.mkdir(exist_ok=True, parents=True)
    actor, _ = subset(src, tuple(PHASES) + tuple(KEYS))
    clips = {c.name: c for c in actor.a.animations}

    def frames(name):
        return embedded_frames(
            Path("CastViewer/assets"), src.stem, clips[name].extras["actionId"]
        )

    gpu = Renderer()
    poses = {}
    try:
        for group in (PHASES, KEYS):
            lift = next(name for name in group if name.startswith("BeingLifted"))
            ref = frames(lift)
            if not all(
                check_reverse(frames(name), ref, keys) for name, keys in group.items()
            ):
                raise ValueError(f"{lift} timing differs from carry or drop")
            orig = tracks_for(actor, clips[lift])
            tr = {k: v.copy() for k, v in orig.items()}
            solve(gpu, src.stem, clips[lift], actor, tr, 56, mobile=True, toe_weight=0)
            resolve(src.stem, clips[lift], actor, tr, orig)
            for name, keys in group.items():
                poses[name] = {key: v[list(keys)] for key, v in tr.items()}

        def apply(b, c, a, tr, orig):
            if c.name in poses:
                for key in tr:
                    tr[key][:-1] = poses[c.name][key]
            else:
                step(gpu, b, c, a, tr, orig)

        with TemporaryDirectory(dir=dst.parent) as tmp:
            result = Path(tmp) / src.name
            refit(src, result, only=ACTIONS | set(poses), hook=apply)
            bad = rejected(src.stem, reference, result)
            if bad:
                raise ValueError(bad)
            result.replace(dst)
    finally:
        gpu.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("src", "dst", "reference"):
        p.add_argument(key, type=Path)
    refine(**vars(p.parse_args()))
