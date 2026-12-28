"""Refine Archer body poses and fit the back quiver independently in 16 views."""

import argparse
from pathlib import Path

import numpy as np
from scipy.optimize import minimize
from scipy.spatial.transform import Rotation

from archer_clearance import native
from archer_refine import PLANTED, restrict
from batches import height, reference_height
from carryfit import subset
from guard_bank import solve
from pixel_pose import COUNT, _attachments, _linearize, _surface, _world, sample
from repair_cast import refit, tracks_for, validate
from sequence_fit import masks
from shield_fit import rotation_gradient
from spatial_splat import Renderer

# Selected after comparing full clips and checking contacts and seams.
MOBILE = {
    "BeingHitSword",
    "BeingStrangled",
    "BeingStunnedSword",
    "DyingBow",
    "DyingSword",
    "DyingUpright",
    "ExecutingSword",
    "FallingBackSword",
    "FallingBackUpright",
    "GettingFreeFromWasp",
    "LookingLeftAlerted",
    "LookingRightAlerted",
    "Menacing",
    "ParryingLowLeftSmalltalk",
    "ParryingLowRightSmalltalk",
    "ParryingLowSword",
    "Provoking",
    "Rolling",
    "Searching",
    "StandingUp",
    "StrikingLeftSmalltalk",
    "StrikingLeftSword",
    "StrikingLowRightSmalltalk",
    "StrikingStraightSword",
    "TransitionMenacingWaitingSword",
    "TransitionRunningUprightWaitingUpright",
    "TransitionWaitingAlertedWaitingUprightOfficer",
    "TransitionWaitingSwordMenacing",
    "TransitionWaitingSwordParryingSword",
    "TransitionWaitingUprightBoredWaitingUpright",
    "TransitionWaitingUprightRunningUpright",
    "TransitionWaitingUprightWaitingUprightBored",
    "Turning",
    "TurningAlerted",
    "WaitingUprightBored",
    "WaitingUprightBoredRandom",
    "WakingUp",
    "Weeping",
    "WriggleUnderNet",
}
UPPER = {
    "ClimbingLadderDown",
    "ClimbingLadderDownAlerted",
    "ClimbingLadderUp",
    "ClimbingLadderUpAlerted",
    "RunningUpright",
    "TransitionClimbingLadderDownWaitingUpright",
    "TransitionClimbingLadderDownWaitingUprightAlerted",
    "TransitionWaitingUprightClimbingLadderUp",
    "TransitionWaitingUprightClimbingLadderUpAlerted",
    "TransitionWaitingUprightSitting",
    "WalkingAlerted",
}
FREE = {
    "StandingUpBow",
    "TransitionClimbingLadderUpWaitingCrouched",
    "TransitionClimbingLadderUpWaitingUprightAlerted",
    "TransitionRunningAlertedWalkingAlerted",
    "TransitionWaitingCrouchedClimbingLadderDown",
    "TransitionWaitingUprightClimbingLadderDownAlerted",
}
SKIP = (
    "BeingLifted",
    "BeingDropped",
    "BeingCarried",
    "TransitionLoadingBow",
    "TransitionUnloadBow",
    "WaitingHidden",
)


def fit_quiver(bank, c, a, tr, gpu):
    n = len(c.extras["frames"])
    px = height(bank) / reference_height(a.a.asset.extras, np.ptp(a.v[:, 1]))
    lut, props = _surface(a)
    w = _world(a, tr, n)
    base, _, pos, _ = _linearize(a, w, ["Hips"], px, lut)
    clouds, *_ = _attachments(a, w, tr, props, px, pos)
    clouds.pop("Quiver")
    prim = a.a.meshes[a.nodes[a.names["Quiver"]].mesh].primitives[0]
    verts = a.get(prim.attributes.POSITION)
    ids, bc = sample(
        verts, a.get(prim.indices).reshape(-1, 3), np.random.default_rng(7441), 700
    )
    v = np.einsum("ij,ijk->ik", bc, verts[ids]) * px
    pts = np.concatenate([base, *clouds.values(), np.zeros((n, len(v), 3))], 1).astype(
        "f"
    )
    weights = np.full(pts.shape[1], 0.26, "f")
    weights[:COUNT] = 0.68
    weights[-len(v) :] = 0.4
    images = masks(bank, c)
    if images.shape[-1] % 4:
        images = np.pad(images, ((0, 0), (0, 0), (1, 1), (1, 1)))
    r0 = Rotation.from_quat(tr["Quiver", "rotation"][:n]).as_matrix()
    center = np.array([0.0, -2.0, 0.0])
    scales = tr["Quiver", "scale"][:n]
    if not np.all(scales > 0):
        return
    pivot = tr["Quiver", "translation"][:n] * px + r0 @ center

    # A ten-pixel lever gives angles and translations comparable step sizes.
    def loss(x):
        x = x.reshape(n, 6)
        y = x[:, 3:] / 10
        R = Rotation.from_rotvec(y).as_matrix() @ r0
        arm = (v * scales[:, None] - center) @ R.transpose(0, 2, 1)
        pts[:, -len(v) :] = arm + (pivot + x[:, :3])[:, None]
        e, g = gpu(pts, weights, images)
        g = g[:, -len(v) :].astype(float)

        tau = np.cross(arm, g).sum(1)
        gy = rotation_gradient(y, tau)
        prior = np.array([3.0] * 3 + [1.4] * 3)
        return (
            e + np.sum(x * x * prior),
            (np.column_stack([g.sum(1), gy / 10]) + 2 * x * prior).ravel(),
        )

    x = np.zeros(n * 6)
    res = minimize(
        loss,
        x,
        method="L-BFGS-B",
        bounds=[(-2, 2)] * len(x),
        jac=True,
        options={"maxiter": 80, "maxls": 45, "ftol": 1e-6},
    )
    if res.status == 2:
        # A failed float32 line search returns the previous iterate. Rescore
        # that pose directly against the unmodified quiver.
        score, grad = loss(res.x)
        limit = loss(x)[0]
        if not (np.isfinite(grad).all() and np.isfinite(score) and score < limit):
            print("stalled", c.name)
            return
        print(bank, c.name, "line search stopped after improvement", limit, score)
    elif res.status not in (0, 1) or not np.isfinite(res.fun):
        raise ValueError(f"{bank}/{c.name} quiver fit failed {res.message}")
    z = res.x.reshape(n, 6)
    R = Rotation.from_rotvec(z[:, 3:] / 10).as_matrix() @ r0
    tr["Quiver", "rotation"][:n] = Rotation.from_matrix(R).as_quat()
    tr["Quiver", "translation"][:n] = (pivot + z[:, :3] - R @ center) / px


def balance(src, dst):
    if src.resolve() == dst.resolve() or src.name != "Archer00.glb":
        raise ValueError("Provide Archer00.glb and a separate output")
    a, _ = subset(src, ("",))
    quiver = {
        c.name
        for c in a.a.animations
        if not c.name.startswith(SKIP)
        and c.name != "AimingWithBow"
        and ("Quiver", "rotation") in tracks_for(a, c)
        and np.all(tracks_for(a, c)["Quiver", "scale"] > 0)
    }
    gpu = Renderer()

    def step(b, c, a, tr, orig):
        # Both solves use the same starting surface. Otherwise a tilted
        # quiver can pull the spine away from a well matched silhouette.
        if c.name in quiver:
            q = {k: v.copy() for k, v in tr.items()}
            fit_quiver(b, c, a, q, gpu)
        if c.name in MOBILE:
            solve(
                gpu,
                b,
                c,
                a,
                tr,
                12,
                mobile=True,
                toe_weight=16000 if c.name in PLANTED else None,
                restrict=restrict,
            )
        elif c.name in UPPER:
            solve(
                gpu,
                b,
                c,
                a,
                tr,
                16,
                upper_only=True,
                lock_ends=len(c.extras["frames"]) > 2,
            )
        elif c.name in FREE:
            solve(gpu, b, c, a, tr, 18, mobile=True)
        if c.name in MOBILE | UPPER | FREE:
            native(b, c, a, tr, orig)
        if c.name in quiver:
            tr.update({k: v for k, v in q.items() if k[0] == "Quiver"})

        # Reproduce the normalized rotations of the individually screened
        # clips before merging. Tiny differences here affect the hand solve.
        for key, values in tr.items():
            if key[1] == "rotation" and not np.array_equal(values, orig[key]):
                tr[key] = validate(
                    values, key[1], len(c.extras["frames"]), c.extras["loop"]
                )

    try:
        refit(src, dst, only=quiver | MOBILE | UPPER | FREE, hook=step)
    finally:
        gpu.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    args = p.parse_args()
    balance(args.src, args.dst)
