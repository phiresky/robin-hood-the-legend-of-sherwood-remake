"""Refine airborne and supporting limbs while preserving existing action joins.

Run from the campaign workspace with an input and output GLB. The candidate
passes temporal and equipment checks. Compare rendered frames before publishing.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from armfit import align
from batches import height
from inverse_pose import _differences, _floor
from pixel_guard import rejected
from pixel_pose import (
    COUNT,
    SIDES,
    _attachments,
    _linearize,
    _surface,
    _world,
)
from repair_cast import refit
from scipy.optimize import minimize
from scipy.spatial.transform import Rotation
from sequence_fit import cameras, masks, silhouette_loss

from scripts.sprite_trace.campaign.temporal_audit import travel
from scripts.third_person.actors import Model

LIFT = "BeingLiftedLittleJohn"
DROP = "BeingDroppedLittleJohn"
LADDERS = {
    "ClimbingLadder" + direction + mode
    for direction in ("Up", "Down")
    for mode in ("", "Alerted")
}
KNEEL = {"TransitionWaitingUprightSpecial", "TransitionSpecialWaitingUpright"}


def select(bank, actions):
    if bank.startswith("Knight"):
        return set()
    requested = LADDERS | {LIFT, DROP}
    if bank == "RobinTown":
        requested.add("ExecutingSword")
    if bank.startswith("Soldier A"):
        requested.add("TransitionCharging")
    if bank == "WomanCivilianPoor":
        requested.update(KNEEL)
    return set(actions) & requested


def _solver(actor, world, tr, clip, bank, px, names):
    n = len(world)
    lut, props = _surface(actor)
    cloud, jac, pos, markers = _linearize(actor, world, names, px, lut)
    equipment, *_ = _attachments(actor, world, tr, props, px, pos)
    if equipment:
        cloud = np.concatenate([cloud, *equipment.values()], axis=1)
    target = masks(bank, clip)
    weights = np.full(cloud.shape[1], 0.26, "f")
    weights[:COUNT] = 0.68
    jac = np.ascontiguousarray(jac[:, :-3]).reshape(n, -1, COUNT * 3)
    p = jac.shape[1]
    toes = pos[:, 4:6]
    toe_jac = markers[:, :-3, 4:6].reshape(n, p, 6)
    smooth = _differences(clip)
    prior = np.full((n, p), 350.0)
    # A passenger's feet are in the air. Ladder feet touch successive rungs.
    # Neither moves on the ground plane, unlike a charge or an execution.
    supported = np.zeros((n, 2), bool)
    slide = np.zeros_like(toes)
    if clip.name not in LADDERS | {LIFT, DROP}:
        floor = _floor(actor, px)
        if floor is not None:
            ground = np.abs(toes[:, :, 1] - floor) <= 1.25
            supported = ground & np.roll(ground, -1, axis=0)
            supported[-1] = False
            delta = np.roll(toes, -1, axis=0) - toes
            axis = np.array(travel(clip.name) or (0, 0))
            distance = np.asarray(clip.extras["frames"])[:, 1]
            delta[:, :, [0, 2]] += np.roll(distance, -1)[:, None, None] * axis
            delta[:, :, 1] = 0
            slide = delta / np.maximum(
                1, np.linalg.norm(delta, axis=2, keepdims=True) / 3
            )

    # Joint rotations are preconditioned by their influence on ankle and
    # toe displacement. Never change root motion, hand poses or equipment.
    support = np.repeat(supported | np.roll(supported, 1, axis=0), 3, axis=1)
    gram = (toe_jac * (2 + 25 * support[:, None])) @ toe_jac.transpose(0, 2, 1)
    if supported.any():
        clearance = toe_jac[:, :, 1::3]
        gram += 14000 * (clearance @ clearance.transpose(0, 2, 1))
    gram += np.eye(p)[None] * prior[:, None]
    change = np.linalg.inv(np.linalg.cholesky(gram))
    change[[0, -1]] = 0
    if clip.name in (LIFT, DROP):
        # The carrier supports the passenger's right knee on the penultimate
        # key. Hold that thigh fixed on both the pickup and its reverse.
        k = -2 if clip.name == LIFT else 1
        j = names.index("RightUpLeg") * 3
        change[k, :, j : j + 3] = 0

    def objective(raw):
        step = (raw.reshape(n, 1, p) @ change)[:, 0]
        candidate = cloud.copy()
        candidate[:, :COUNT] += (step[:, None].astype("f") @ jac).reshape(n, COUNT, 3)
        score, g = silhouette_loss(candidate, weights, target)
        grad = (jac @ g[:, :COUNT].reshape(n, COUNT * 3, 1))[:, :, 0].astype(float)
        drift = (step[:, None] @ toe_jac).reshape(n, 2, 3)
        slip = (np.roll(drift, -1, axis=0) - drift + slide) * supported[:, :, None]
        velocity = 430 * (smooth @ step)
        score += 0.5 * (raw @ raw + np.sum(step * velocity)) + 42 * np.sum(slip**2)
        force = 84 * (np.roll(slip, 1, axis=0) - slip)
        grad += velocity + (toe_jac @ force.reshape(n, 6, 1))[:, :, 0]
        return score, raw + (change @ grad[:, :, None]).ravel()

    result = minimize(
        objective, np.zeros(n * p), jac=True, method="L-BFGS-B", options={"maxiter": 14}
    )
    if not np.isfinite(result.fun):
        raise ValueError(f"{bank}/{clip.name}: invalid image fit")
    shift = (result.x.reshape(n, 1, p) @ change).reshape(n, -1, 3)
    return shift / max(1, np.linalg.norm(shift, axis=2).max() / 0.22)


def _suspended_seed(actor, tr, n, px, bank, clip):
    """Recover the lower-leg volume from the middle of the scoop.

    During the transfer the carrier occludes one side of the passenger.
    Look for consensus below the torso, where the only common surface is
    the hanging legs. This provides a new starting point if a foot lies
    entirely outside the silhouette and cannot follow its local gradient.
    """
    world = _world(actor, tr, n)
    hips = world[2, actor.names["Hips"], :3, :3]
    target = masks(bank, clip)[2]
    grid = np.mgrid[-36:0, 10:21, -12:30].reshape(3, -1)
    x, y = np.floor(cameras().reshape(16, 2, 3) @ grid).astype(int).transpose(1, 0, 2)
    mid = target.shape[-1] // 2
    votes = target[np.arange(16)[:, None], y + mid, x + mid].sum(axis=0)
    points = grid[:, votes >= 13]
    if points.shape[1] < 30:
        return
    split = np.median(points[0])
    for side, half in zip(SIDES, (points[0] <= split, points[0] > split), strict=True):
        if not half.any():
            continue
        thigh = side + "UpLeg"
        hip = world[2, actor.names[thigh], :3, 3] * px
        foot = world[2, actor.names[side + "Foot"], :3, 3] * px
        goal = np.median(points[:, half], axis=1) - hip
        arm = foot - hip
        if np.linalg.norm(arm - goal) < 3 or np.linalg.norm(goal) < 5:
            continue
        steer = Rotation.from_matrix(align(arm, goal)).as_rotvec()
        steer /= max(1.0, np.linalg.norm(steer) / 0.85)
        local = np.linalg.solve(hips, steer) * np.linalg.norm(hips[:, 0])
        q = tr[thigh, "rotation"]
        q[2] = (Rotation.from_rotvec(local) * Rotation.from_quat(q[2])).as_quat()


def hook(bank, clip, actor, tr, original):
    n = len(clip.extras["frames"])
    if n < 3 or not select(bank, [clip.name]):
        return
    px = height(bank) / np.ptp(actor.v[:, 1])
    names = [s + j for s in SIDES for j in ("UpLeg", "Leg", "Foot")]
    parent = {child: i for i, node in enumerate(actor.nodes) for child in node.children}
    if clip.name == DROP and hasattr(actor, "_lift_solution"):
        old, revised = actor._lift_solution
        if all(
            original[key][:n].shape == initial.shape
            and np.allclose(
                np.abs((initial[::-1] * original[key][:n]).sum(1)), 1.0, atol=1e-5
            )
            for key, initial in old.items()
        ):
            for key, values in revised.items():
                tr[key][:n] = values[::-1]
            return
    if clip.name in (LIFT, DROP) and n == 5:
        _suspended_seed(actor, tr, n, px, bank, clip)
    for _ in range(2):
        world = _world(actor, tr, n)
        step = _solver(actor, world, tr, clip, bank, px, names)
        for j, name in enumerate(names):
            axis = world[:, parent[actor.names[name]], :3, :3]
            local = np.linalg.solve(axis, step[:, j, :, None])[:, :, 0]
            local *= np.linalg.norm(axis[:, :, 0], axis=1)[:, None]
            track = tr[name, "rotation"]
            track[1 : n - 1] = (
                Rotation.from_rotvec(local[1:-1]) * Rotation.from_quat(track[1 : n - 1])
            ).as_quat()

    if clip.name == LIFT:
        actor._lift_solution = tuple(
            {(name, "rotation"): tracks[name, "rotation"][:n].copy() for name in names}
            for tracks in (original, tr)
        )


def fit(src, dest):
    if src.resolve() == dest.resolve() or src.name != dest.name:
        raise ValueError("Use the same bank name in a separate directory")
    dest.parent.mkdir(parents=True, exist_ok=True)
    names = [a["name"] for a in Model(src).doc["animations"]]
    allowed = select(src.stem, names)
    while True:
        refit(
            src,
            dest,
            only=allowed,
            hook=hook,
            isolated=True,
            references=("WaitingUpright",),
        )
        changed = json.loads(dest.with_suffix(".json").read_bytes())
        blockers = rejected(src.stem, src, dest) if changed else {}
        drop = set(changed) & set(blockers)
        if not drop:
            return
        if drop & {LIFT, DROP}:
            drop.update({LIFT, DROP})
        if drop & KNEEL:
            drop.update(KNEEL)
        print(src.stem, blockers, flush=True)
        allowed -= drop


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    fit(args.source, args.destination)
