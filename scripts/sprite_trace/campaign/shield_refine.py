"""Refit shield soldier movement, strikes and gestures on the screened rig."""

import argparse
from functools import partial
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from carryfit import subset
from guard_bank import solve
from halberd_hands import articulate, prop_scale
from hand_intersections import audit
from pixel_guard import rejected
from repair_cast import refit, tracks_for
from shield_bank import FILE
from shield_fit import fit
from shield_hands import solve_arm
from spatial_splat import Renderer

MOBILE = {"WaitingAlerted", "FallingInHole"}
PARRY = {
    "StrikingRoundRightSword",
    "StrikingSemiroundRightSword",
    "StrikingRightSmalltalk",
    "ParryingRightSmalltalk",
    "ParryingLeftSmalltalk",
    "ParryingLowRightSmalltalk",
    "ParryingLowLeftSmalltalk",
    "ParryingLowSword",
}
GESTURES = {
    "StandingUpSword",
    "WakingUp",
    "Hitting",
    "Rolling",
    "BeingStrangled",
    "DrinkingAle",
    "WriggleUnderNet",
    "TakingNet",
    "Placeholder155",
}


def blend(tr, orig, weight):
    n = len(weight)
    for key, v in tr.items():
        if key[1] == "rotation":
            start = Rotation.from_quat(orig[key][:n])
            rotation = (start.inv() * Rotation.from_quat(v[:n])).as_rotvec()
            v[:n] = (start * Rotation.from_rotvec(rotation * weight[:, None])).as_quat()
        else:
            v[:n] = orig[key][:n] + (v[:n] - orig[key][:n]) * weight[:, None]


def move(gpu, b, c, a, tr, orig):
    n = len(c.extras["frames"])
    solve(gpu, b, c, a, tr, 15, mobile=True)
    weight = np.full(n, 0.9)
    # Anchor both ends of each ladder traversal. Two-key transitions have
    # no interior samples, so allow a small shift at the join.
    if "Ladder" in c.name:
        weight[[0, -1]] = 0.015 if n == 2 else 0
    if c.name == "WaitingAlerted":
        weight[[0, -1]] = 0
    blend(tr, orig, weight)


def pose(gpu, b, c, a, tr, orig):
    if c.name == "StandingUp":
        solve(gpu, b, c, a, tr, 17, upper_only=True, lock_ends=True)
    elif c.name in PARRY:
        solve(gpu, b, c, a, tr, 11, upper_only=True, lock_ends=True)
        fit(b, c, a, tr, gpu, combat=True, separate=c.name.startswith("Striking"))
    elif c.name in GESTURES:
        solve(gpu, b, c, a, tr, 8, upper_only=True, lock_ends=False)
        if c.name == "Hitting":
            for key in tr:
                if key[0] in ("LeftArm", "LeftForeArm", "RightArm", "RightForeArm"):
                    tr[key] = orig[key].copy()
        fit(b, c, a, tr, gpu, combat=True)
        if c.name == "WakingUp":
            for mode in ("rotation", "translation"):
                tr["Shield", mode][:2] = orig["Shield", mode][:2]
        if c.name == "Hitting":
            for k in (3, 4, 5):
                r = Rotation.from_quat(tr["Shield", "rotation"][k])
                tr["Shield", "translation"][k] += r.apply([0.0, 0.0, 4.0]) / prop_scale(
                    a, b
                )
                tr["Shield", "rotation"][k] = (
                    r * Rotation.from_euler("y", 180, degrees=True)
                ).as_quat()
            punch(gpu, b, c, a, tr)
    else:
        move(gpu, b, c, a, tr, orig)


def punch(gpu, b, c, a, tr):
    # The source holds the extended fist for two keys.
    if len(c.extras["frames"]) != 8:
        raise ValueError("Unexpected punch timing")
    original = {key: v.copy() for key, v in tr.items()}
    for v in tr.values():
        v[3] = v[4]
    solve(gpu, b, c, a, tr, 18, mobile=True)
    # Retain part of the original stride to keep the back foot planted.
    legs = {
        key: v
        for key, v in tr.items()
        if key[0].endswith(("Leg", "Foot", "ToeBase")) or key[0] == "Hips"
    }
    blend(legs, original, np.full(8, 0.73))
    # Seed the face of the shield behind the left shoulder during extension.
    tr["Shield", "translation"][3:6] = np.array([10.0, 32.0, -7.0]) / prop_scale(a, b)
    tr["Shield", "rotation"][3:6] = Rotation.from_euler(
        "zy", [25, 152], degrees=True
    ).as_quat()
    fit(b, c, a, tr, gpu, combat=True)
    for v in tr.values():
        v[4] = v[3]


def extension(gpu, b, c, a, tr, orig):
    """Match the visible board width and fist height at full extension."""
    up = np.array([-0.52, 0.86, 0.06])
    right = np.cross(up, [0.68, 0.22, -0.7])
    right /= np.linalg.norm(right)
    up /= np.linalg.norm(up)
    basis = np.stack([right, up, np.cross(right, up)], axis=1)
    tr["Shield", "rotation"][3:5] = Rotation.from_matrix(basis).as_quat()
    tr["Shield", "translation"][3:5] = np.array([11.5, 32.0, -0.5]) / prop_scale(a, b)
    # Anchor the board and its supporting arm while refitting the torso.
    anchor = {k: v.copy() for k, v in tr.items()}
    for _ in range(13):
        solve(gpu, b, c, a, tr, 1, upper_only=True, lock_ends=False)
        for k, v in tr.items():
            if k[0] in ("Shield", "LeftArm", "LeftForeArm", "LeftHand"):
                v[:] = anchor[k]
            else:
                v[:3] = anchor[k][:3]
                v[4] = v[3]
                v[5:] = anchor[k][5:]


def transfer(src, dst, donor, names, *, curl=False):
    a, _ = subset(donor, tuple(names))
    lookup = {c.name: tracks_for(a, c) for c in a.a.animations if c.name in names}
    if set(lookup) != names:
        raise ValueError(f"Missing tracks {names-lookup.keys()}")

    def apply(bank, c, actor, tr, orig):
        t = lookup[c.name]
        for key in set(tr) - t.keys():
            if "Curl" in key[0]:
                tr[key][:] = [0, 0, 0, 1]
            else:
                raise ValueError((c.name, key))
        tr.update(t)
        if curl and c.name == "DrinkingAle":
            ref = tracks_for(
                actor, next(q for q in actor.a.animations if q.name == "WaitingSword")
            )
            for i in [1, 2, 3]:
                key = "RightCurl" + str(i), "rotation"
                tr[key] = np.tile(
                    [0.0, 0.0, 0.0, 1.0], (len(c.extras["frames"]) + 1, 1)
                )
                tr[key][c.extras["actionDone"] :] = ref[key][0]

    refit(src, dst, only=names, hook=apply)


# These follow-up fits improved the silhouette and retained contact and
# transition bounds. Other poses keep the earlier shield trajectory.
BOARD = {
    "BeingHitSword",
    "BeingWeakSword",
    "ClimbingLadderDown",
    "ClimbingLadderDownAlerted",
    "ClimbingLadderUp",
    "ClimbingLadderUpAlerted",
    "ExecutingSword",
    "ExtractingArrowUpright",
    "GatheringSoldiers",
    "LeaningOut",
    "LookingLeft",
    "LookingLeftAlerted",
    "LookingRight",
    "LookingRightAlerted",
    "Menacing",
    "Pointing",
    "Provoking",
    "Searching",
    "StrafingLeftSword",
    "StrafingRightSword",
    "StrikingLeftSmalltalk",
    "StrikingLeftSword",
    "StrikingLowLeftSmalltalk",
    "StrikingLowRightSmalltalk",
    "StrikingStraightStrongSword",
    "StrikingStraightSword",
    "TransitionClimbingLadderDownWaitingUpright",
    "TransitionClimbingLadderDownWaitingUprightAlerted",
    "TransitionClimbingLadderUpWaitingCrouched",
    "TransitionClimbingLadderUpWaitingUprightAlerted",
    "TransitionLeaningOutWaitingAlerted",
    "TransitionMenacingWaitingSword",
    "TransitionParryingSwordWaitingSword",
    "TransitionRunningAlertedWaitingAlerted",
    "TransitionRunningAlertedWalkingAlerted",
    "TransitionRunningUprightWaitingUpright",
    "TransitionRunningUprightWalkingUpright",
    "TransitionSittingWaitingUpright",
    "TransitionSpecialWaitingUpright",
    "TransitionWaitingAlertedLeaningOut",
    "TransitionWaitingAlertedRunningAlerted",
    "TransitionWaitingAlertedWaitingUprightOfficer",
    "TransitionWaitingAlertedWalkingAlerted",
    "TransitionWaitingCrouchedClimbingLadderDown",
    "TransitionWaitingSwordMenacing",
    "TransitionWaitingSwordParryingSword",
    "TransitionWaitingUprightBoredWaitingUpright",
    "TransitionWaitingUprightClimbingLadderDownAlerted",
    "TransitionWaitingUprightClimbingLadderUp",
    "TransitionWaitingUprightClimbingLadderUpAlerted",
    "TransitionWaitingUprightRunningUpright",
    "TransitionWaitingUprightSpecial",
    "TransitionWaitingUprightWaitingAlerted",
    "TransitionWaitingUprightWaitingUprightBored",
    "TransitionWaitingUprightWalkingUpright",
    "TransitionWalkingAlertedRunningAlerted",
    "TransitionWalkingAlertedWaitingAlerted",
    "TransitionWalkingUprightRunningUpright",
    "TransitionWalkingUprightWaitingUpright",
    "Turning",
    "TurningAlerted",
    "WaitingAlerted",
    "WaitingUprightBored",
    "WaitingUprightBoredRandom",
    "WalkingBackwardsSword",
    "WalkingStairs",
    "WalkingStairsAlerted",
}


def board_pose(gpu, b, c, a, tr, orig):
    fit(b, c, a, tr, gpu, combat=True)


def run(work, root, *, reuse=False):
    def stage(name):
        out = work / name / FILE
        out.parent.mkdir(parents=True, exist_ok=True)
        return out

    src = work / "screened" / FILE
    actor, _ = subset(src, ("",))
    ladders = {c.name for c in actor.a.animations if "Ladder" in c.name}
    if len(ladders) != 12:
        raise ValueError("Expected twelve ladder actions")
    names = ladders | MOBILE | PARRY | GESTURES | {"StandingUp"}
    gpu = Renderer()
    try:
        if not reuse:
            refit(src, stage("movement"), only=names, hook=partial(pose, gpu))
            transfer(work / "combat" / FILE, stage("merged"), stage("movement"), names)
            refit(
                stage("merged"),
                stage("boards"),
                only=BOARD,
                hook=partial(board_pose, gpu),
            )
        refit(
            stage("boards"),
            stage("extension"),
            only={"Hitting"},
            hook=partial(extension, gpu),
        )
    finally:
        gpu.close()
    names |= BOARD
    holds = (
        BOARD
        | PARRY
        | {
            "Hitting",
            "BeingStrangled",
            "Placeholder155",
            "TakingNet",
            "StandingUpSword",
        }
    )
    articulate(
        stage("extension"),
        stage("movement-hands"),
        solver=partial(solve_arm, shield_grips=holds),
        include_shoulder=True,
    )
    if hits := audit(stage("movement-hands")):
        raise ValueError(f"Intersecting hands {hits[:5]}")
    dst = stage("refined")
    transfer(work / "combined" / FILE, dst, stage("movement-hands"), names, curl=True)
    sources = sorted((root / "models").glob("Soldier A0?.glb"))
    if len(sources) != 6:
        raise ValueError("Expected six uniforms")
    for source in sources:
        if bad := rejected(source.stem, source, dst):
            raise ValueError(source.stem, bad)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("work", type=Path)
    p.add_argument("--root", type=Path, default=Path("../phase2"))
    args = p.parse_args()
    run(args.work, args.root)
