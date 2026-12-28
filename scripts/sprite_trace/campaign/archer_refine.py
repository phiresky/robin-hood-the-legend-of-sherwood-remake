"""Refine archer poses with mobile endpoints, checked against neighboring clips."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation as R

from archer_clearance import native
from archer_contacts import (
    ENTER,
    EXIT,
    LOOK,
    LOOK_BOW,
    LOOK_HANDS,
    LOOK_IN,
    LOOK_KEYS,
    LOOK_OUT,
    START,
    STOP,
)
from archer_motion import step as motion
from carryfit import subset
from fidelity import embedded_frames
from guard_bank import solve
from halberd import prop_scale
from pixel_guard import rejected
from pose_matches import signature, visible_tracks
from reconstruct_bow import _axes, _put
from repair_cast import refit, tracks_for, validate
from spatial_splat import Renderer
from stock_swing import grip

# Whole clips selected after paired renders. Keep the existing fit for
# actions that lost a contact, camera-space overlap or color fidelity.
BODY = {
    "BeingDead",
    "BeingDeadBow",
    "BeingDeadFallenBack",
    "BeingDeadFallenBackBow",
    "BeingDeadFallenBackSword",
    "BeingDeadSword",
    "BeingHitSword",
    "BeingStrangled",
    "BeingStunnedSword",
    "BeingWeakSword",
    "ClimbingLadderDown",
    "ClimbingLadderDownAlerted",
    "ClimbingLadderUp",
    "ClimbingLadderUpAlerted",
    "DyingBow",
    "DyingSword",
    "DyingUpright",
    "ExecutingSword",
    "FallingBackBow",
    "FallingBackSword",
    "FallingBackUpright",
    "GatheringSoldiers",
    "GettingFreeFromWasp",
    "LookingLeft",
    "LookingLeftAlerted",
    "LookingRight",
    "LookingRightAlerted",
    "Menacing",
    "ParryingLeftSmalltalk",
    "ParryingLowLeftSmalltalk",
    "ParryingLowRightSmalltalk",
    "ParryingLowSword",
    "ParryingRightSmalltalk",
    "ParryingSword",
    "Pointing",
    "Provoking",
    "Searching",
    "Special",
    "StandingUp",
    "StrikingLeftSmalltalk",
    "StrikingLeftSword",
    "StrikingLowLeftSmalltalk",
    "StrikingLowRightSmalltalk",
    "StrikingRightSmalltalk",
    "StrikingStraightSword",
    "Turning",
    "TurningAlerted",
    "WakingUp",
    "Weeping",
    "WriggleUnderNet",
}
PLANTED = {"Placeholder155", "StandingUpSword", "StrafingRightSword", "WalkingSword"}
TRANSITIONS = {
    "Rolling",
    "TransitionCharging",
    "TransitionClimbingLadderDownWaitingUpright",
    "TransitionClimbingLadderDownWaitingUprightAlerted",
    "TransitionClimbingLadderUpWaitingCrouched",
    "TransitionClimbingLadderUpWaitingUprightAlerted",
    "TransitionLoweringSword",
    "TransitionMenacingWaitingSword",
    "TransitionParryingSwordWaitingSword",
    "TransitionRaisingSword",
    "TransitionRunningAlertedWaitingAlerted",
    "TransitionRunningAlertedWalkingAlerted",
    "TransitionRunningUprightWaitingUpright",
    "TransitionRunningUprightWalkingUpright",
    "TransitionSittingWaitingUpright",
    "TransitionSpecialWaitingUpright",
    "TransitionWaitingAlertedRunningAlerted",
    "TransitionWaitingAlertedWaitingUpright",
    "TransitionWaitingAlertedWaitingUprightOfficer",
    "TransitionWaitingAlertedWalkingAlerted",
    "TransitionWaitingCrouchedClimbingLadderDown",
    "TransitionWaitingSwordMenacing",
    "TransitionWaitingSwordParryingSword",
    "TransitionWaitingUprightBoredWaitingUpright",
    "TransitionWaitingUprightClimbingLadderDownAlerted",
    "TransitionWaitingUprightClimbingLadderUp",
    "TransitionWaitingUprightRunningUpright",
    "TransitionWaitingUprightSitting",
    "TransitionWaitingUprightSpecial",
    "TransitionWaitingUprightWaitingAlerted",
    "TransitionWaitingUprightWaitingUprightBored",
    "TransitionWaitingUprightWalkingUpright",
    "TransitionWalkingAlertedRunningAlerted",
    "TransitionWalkingAlertedWaitingAlerted",
    "TransitionWalkingUprightRunningUpright",
    "TransitionWalkingUprightWaitingUpright",
    "WaitingUprightBored",
    "WaitingUprightBoredRandom",
}
REPEATS = {
    "WaitingUprightBored": {k: ("WaitingUpright", min(k, 6 - k)) for k in range(6)},
    "WaitingUprightBoredRandom": {
        0: ("WaitingUpright", 0),
        7: ("WaitingUprightBoredRandom", 1),
        2: ("WaitingUprightBoredRandom", 6),
    },
    "TransitionWaitingUprightBoredWaitingUpright": dict.fromkeys(
        (0, 1), ("WaitingUpright", 0)
    ),
    "TransitionWaitingUprightWaitingUprightBored": dict.fromkeys(
        (0, 1), ("WaitingUpright", 0)
    ),
    "TransitionWaitingUprightWalkingUpright": {0: ("WaitingUpright", 0)},
    "TransitionWalkingUprightWaitingUpright": {1: ("WaitingUpright", 0)},
}


def restrict(name, names, step):
    # Bound changes at the arm swing, leg plant and adjacent cycle seams.
    if name.startswith("TransitionRunningUpright"):
        step[-2:, names.index("LeftForeArm")] = 0
        step[0] *= 0.005
    if name in ("TransitionParryingSwordWaitingSword", START):
        step[0] *= 0.012
    if name == ENTER:
        step[0] *= 0.25
        step[:, names.index("LeftForeArm")] *= 0.05
    if "Sitting" in name:
        step[2:4] = 0
    if name.startswith("TransitionClimbingLadderDownWaitingUpright"):
        step[:, names.index("LeftUpLeg")] *= 0.32
        step[:, names.index("RightArm")] *= 0.45
        step[0] *= 0.001
        step[1] *= 0.18
    if name == "TransitionWaitingUprightClimbingLadderUp":
        step[:, names.index("LeftUpLeg")] *= 0.05
        step[:, names.index("RightArm")] *= 0.45
        step[1] *= 0.1


def lookout(gpu, b, c, a, tr, orig, standing, saved):
    px = prop_scale(a, b)
    if c.name == LOOK_OUT:
        for key, v in tr.items():
            v[:4] = saved[key][:4][::-1]
        return

    def place(seed):
        for k, j in enumerate(LOOK_KEYS[c.name]):
            if seed or not j:
                for key in tr:
                    if key in standing and (
                        not j or key[0].endswith(("Arm", "Shoulder", "Hand"))
                    ):
                        tr[key][k] = standing[key][0]
            if not j:
                continue
            grip(a, tr, k, px, palms=LOOK_HANDS[j], weapon="Bow", wrist_extension=0.05)
            p, z, y = LOOK_BOW[j]
            r = R.from_matrix(np.column_stack([np.cross(y, z), y, z]))
            mat = r.as_matrix()
            tr["Bow", "rotation"][k] = r.as_quat()
            tr["Bow", "translation"][k] = p / px
            rest = p / px - 0.129 * 1.78 * mat[:, 2]
            for node, sign in (("Upper string", 1), ("Lower string", -1)):
                tip = rest + sign * 0.356 * 1.78 * mat[:, 1]
                _put(
                    tr, node, k, tip, _axes(rest - tip, mat[:, 0]), [1.75, 0.356, 1.75]
                )

    place(True)
    solve(gpu, b, c, a, tr, 17, mobile=True)
    place(False)
    if c.name == LOOK:
        for key, v in tr.items():
            v[0] = saved[key][3]
    native(b, c, a, tr, orig)
    if c.name == LOOK_IN:
        saved.update(tr)


def fit(src, dst, root, assets):
    if src.name != "Archer00.glb" or dst.name != src.name:
        raise ValueError("Expected Archer00 source and destination")
    model, _ = subset(src, ("",))
    clips = {c.name: c for c in model.a.animations}
    seeds = REPEATS.keys() | {"WaitingUpright"}
    originals = {n: tracks_for(model, clips[n]) for n in seeds}
    frames = {
        n: embedded_frames(assets, src.stem, clips[n].extras["actionId"]) for n in seeds
    }
    hidden = {
        node.name
        for node in model.nodes
        if node.scale is not None and not np.any(node.scale)
    }
    saved = {}
    chosen = BODY | PLANTED | TRANSITIONS | LOOK_KEYS.keys()
    if not chosen <= clips.keys():
        raise ValueError(chosen - clips.keys())
    gpu = Renderer()

    def apply(b, c, a, tr, orig):
        n = c.name
        if n in LOOK_KEYS:
            return lookout(gpu, b, c, a, tr, orig, originals["WaitingUpright"], saved)
        for k, (other, i) in REPEATS.get(n, {}).items():
            channels = visible_tracks(tr, k, hidden)
            if (
                len(frames[n]) != 16
                or signature(frames[n], k) != signature(frames[other], i)
                or channels != visible_tracks(originals[other], i, hidden)
            ):
                raise ValueError(f"{n} key {k} no longer matches {other} key {i}")
            for key in channels:
                tr[key][k] = originals[other][key][i]
        if "Bored" in n:
            return
        if n in REPEATS:
            # Use the same unit quaternions and hemisphere as a serialized
            # pose bank before linearizing the two-key walk transitions.
            for key, values in tr.items():
                if not np.array_equal(values, orig[key]):
                    tr[key] = validate(
                        values, key[1], len(c.extras["frames"]), c.extras["loop"]
                    )
        attempts = (
            13
            if n in BODY
            or n == ENTER
            or n.startswith("TransitionClimbingLadderDownWaitingUpright")
            else 14 if n in PLANTED else 18
        )
        toe_weight = (
            36000
            if n in PLANTED
            else (16000, 36) if n == "TransitionCharging" else None
        )
        solve(
            gpu,
            b,
            c,
            a,
            tr,
            attempts,
            mobile=True,
            toe_weight=toe_weight,
            restrict=restrict,
        )
        if n in (START, STOP, ENTER, EXIT):
            motion(b, c, a, tr, orig, limit_entry=True)
        native(b, c, a, tr, orig)

    try:
        refit(src, dst, only=chosen, hook=apply)
    finally:
        gpu.close()
    for i in range(6):
        path = root / "models" / f"Archer0{i}.glb"
        failures = rejected(path.stem, path, dst)
        if failures:
            raise ValueError(path.stem, failures)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    p.add_argument("--root", type=Path, default=Path("../phase2"))
    p.add_argument("--assets", type=Path, default=Path("CastViewer/assets"))
    args = p.parse_args()
    fit(args.src, args.dst, args.root, args.assets)
