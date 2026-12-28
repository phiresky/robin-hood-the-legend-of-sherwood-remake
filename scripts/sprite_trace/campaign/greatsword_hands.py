"""Fit shoulders, arms and curled fingers to the greatsword across clip seams."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import torch
from scipy.optimize import minimize
from scipy.spatial.transform import Rotation

from armfit import align, unit
from halberd_hands import articulate, frame, grip_center, prop_scale
from hand_intersections import audit
from precision_feet import world
from repair_cast import refit


def solve_arm(a, world, spans, edges, bind, px, side, spear):
    elbow, hand = a.names[side + "ForeArm"], a.names[side + "Hand"]
    sword = world[:, a.names["Sword"]]
    E, W = [world[:, j, :3, 3] * px for j in (elbow, hand)]

    def normal(x):
        return x / np.linalg.norm(x, axis=1, keepdims=True).clip(1e-8)

    D = normal(sword[:, :3, 1])
    O = sword[:, :3, 3] * px
    P = W + normal(W - E) * 1.8
    distance = np.linalg.norm(P - O, axis=1)
    visible = np.linalg.norm(sword[:, :3, 1], axis=1) > 0.01
    held = (distance < 6.6) & visible
    for name, span in spans.items():
        if name.startswith(("BeingLifted", "BeingDropped", "BeingCarried")):
            held[span] = False
        if name == "GettingFreeFromWasp":
            held[span] = side == "Left"
        if "Ladder" in name and not name.startswith("Being"):
            held[span] = visible[span] & (distance[span] < 8.1)
        if name == "StandingUpSword" and side == "Right":
            held[span] = True
        if name == "Hitting":
            held[span] = side == "Left"
            held[span.start + 6 : span.stop] = True
        if name.startswith("ExtractingArrow"):
            held[span.start : span.start + 9] = side == "Right"
    if (held & ~visible).any():
        raise ValueError(f"{side}: expected a visible sword")
    off = -3.28 if side == "Right" else 3.28
    return fit_grip(a, world, edges, bind, px, side, spear, held, O, D, off)


def fit_grip(
    a,
    world,
    edges,
    bind,
    px,
    side,
    spear,
    held,
    O,
    D,
    off,
    *,
    board=None,
    palm_offset=None,
    lock_axis=False,
    speed_limit=6.2,
    speed_weight=32,
):
    """Solve a complete arm chain against a handle in native pixel coordinates."""
    arm, elbow, hand = [a.names[side + k] for k in ("Arm", "ForeArm", "Hand")]
    U, E, W = [world[:, j, :3, 3] * px for j in (arm, elbow, hand)]
    ids = np.flatnonzero(held)
    if not len(ids):
        return held, np.tile(np.eye(3), (len(world), 4, 1, 1))
    # Corrections multiply on the right of each local joint rotation.
    shoulder = a.names[side + "Shoulder"]
    S = world[:, shoulder, :3, 3] * px
    J = world[:, [shoulder, arm, elbow, hand], :3, :3]
    R = J / np.linalg.norm(J, axis=2, keepdims=True)
    offsets = np.stack([U - S, E - U, W - E], axis=1)
    bone = np.einsum("nkji,nkj->nki", R[:, :3], offsets)
    local = R.copy()
    local[:, 1:] = R[:, :-1].transpose(0, 1, 3, 2) @ R[:, 1:]
    hand_base = np.linalg.inv(bind[hand, :3, :3])
    palm = hand_base @ (
        grip_center(side, spear) if palm_offset is None else palm_offset
    )
    along = hand_base @ frame(side)[:, 2]
    targets = O + D * off

    def tensor(x):
        return torch.as_tensor(x, dtype=torch.float64)

    r = tensor(local)
    arm0, el0, w0, dirs, goal, seg = [tensor(x) for x in (U, E, W, D, targets, bone)]
    center = tensor(palm * np.linalg.norm(J[:, 3, :, 0], axis=1)[:, None])
    axis = tensor(unit(along))
    A, B = edges
    local0 = tensor(
        np.concatenate(
            [
                np.linalg.solve(
                    world[
                        :,
                        next(
                            i
                            for i, n in enumerate(a.nodes)
                            if shoulder in (n.children or [])
                        ),
                        :3,
                        :3,
                    ],
                    world[:, shoulder, :3, :3],
                )[:, None],
                local[:, 1:],
            ],
            axis=1,
        )
    )
    hips = tensor(world[:, a.names["Hips"], :3, 3] * px)
    if board is not None:
        plane, normal = map(tensor, board)

    def travel(w):
        return torch.linalg.vector_norm((w - hips)[A] - (w - hips)[B], dim=1)

    limit = travel(w0).clamp(min=8.5)

    def speeds(rotation):
        return (rotation[A] - rotation[B]).square().sum((2, 3))

    before = speeds(local0).clamp(min=2.7, max=speed_limit)

    lower, upper = off - 0.3, off + 0.3

    def loss(x, contact):
        delta = torch.tensor(x.reshape(-1, 4, 4), requires_grad=True)
        q = torch.zeros((*r.shape[:2], 4), dtype=delta.dtype)
        q[:, :, 3] = 1
        q[ids] = delta
        q = q / torch.linalg.vector_norm(q, dim=-1, keepdim=True).clamp(min=1e-8)
        b, c, d, t = q.unbind(-1)
        z = b * 0
        K = torch.stack([z, -d, c, d, z, -b, -c, b, z], -1).view(-1, 4, 3, 3)
        T = torch.eye(3) + 2 * (K * t[:, :, None, None] + K @ K)
        s, u, e, h = (r @ T).unbind(1)
        u = s @ u
        e = u @ e
        h = e @ h
        armpos = tensor(S) + (s @ seg[:, 0, :, None]).squeeze(-1)
        el = armpos + (u @ seg[:, 1, :, None]).squeeze(-1)
        w = el + (e @ seg[:, 2, :, None]).squeeze(-1)
        diff = w + (h @ center[:, :, None]).squeeze(-1) - goal
        slide = (diff * dirs).sum(1, keepdim=True)
        miss = diff - slide * dirs

        def sq(a):
            return a.square().sum()

        cost = (
            contact * sq(miss[ids])
            + 0.24 * sq(slide[ids])
            + (35 + 2 * contact if lock_axis else 35) * sq((h @ axis - dirs)[ids])
        )
        axial = ((w + (h @ center[:, :, None]).squeeze(-1) - tensor(O)) * dirs).sum(1)
        cost += contact * (
            sq(torch.relu(axial[ids] - upper)) + sq(torch.relu(lower - axial[ids]))
        ) + 12 * sq(slide[ids])
        cost += (
            3 * sq(armpos - arm0)
            + 18 * sq(T[:, 0] - torch.eye(3))
            + 0.42 * sq(w - w0)
            + 0.75 * sq(el - el0)
            + 0.2 * sq(torch.linalg.vector_norm(delta, dim=-1) - 1)
        )
        cost += 0.75 * sq(T[A] - T[B]) + 0.18 * sq(T - torch.eye(3))
        cost += 0.25 * sq((w - w0)[A] - (w - w0)[B])
        cost += speed_weight * sq(torch.relu(speeds(local0 @ T) - before))
        cost += 12 * sq(torch.relu(travel(w) - limit))
        cost += 650 * sq(torch.relu(0.984 - ((h @ axis) * dirs).sum(1)[ids]))
        if board is not None:
            for point, radius in ((el, 1.3), (w, 0.8), (armpos, 1.0)):
                depth = ((point - plane) * normal).sum(1)
                cost += 150 * sq(torch.relu(depth[ids] + radius))
        cost.backward()
        return cost.item(), delta.grad.numpy().ravel()

    x = np.tile([0.0, 0.0, 0.0, 1.0], len(ids) * 4)
    # Start with a soft constraint so the elbow can swivel before locking
    # the palm to the hilt. Each hand has a separate axial range.
    stages = (2.0, 48.0, 320.0, 1800.0)
    if lock_axis:
        stages += (7200.0,)
    for contact in stages:
        res = minimize(
            loss,
            x,
            args=(contact,),
            jac=True,
            method="L-BFGS-B",
            options={"maxiter": 175},
        )
        if res.status not in (0, 1) or not np.isfinite(res.fun):
            raise ValueError(f"Failed {side} grip fit: {res.message}")
        x = res.x
    q = np.tile([0.0, 0.0, 0.0, 1.0], (len(world), 4, 1))
    q[ids] = x.reshape(-1, 4, 4)
    T = Rotation.from_quat(q.reshape(-1, 4)).as_matrix().reshape(-1, 4, 3, 3)
    return held, T


def arrow(bank, c, a, tr, orig):
    if (
        len(c.extras["frames"])
        != {"ExtractingArrowSword": 12, "ExtractingArrowUpright": 10}[c.name]
    ):
        raise ValueError("Unexpected arrow timing")
    # The first touch keeps the tip in the wound. Curl the free fingers,
    # pull the shaft forward and turn it toward the ground before release.
    px = prop_scale(a, bank)
    for k in range(5, 9):
        for i in [1, 2, 3]:
            key = "LeftCurl" + str(i), "rotation"
            tr[key][k] = tr[key][9]
        m = world(a, tr, k)
        hand = m[a.names["LeftGrasp"], :3, 3] * px
        old = tr["ExtractionArrow", "translation"][k] * px
        D = unit(
            (old - hand)
            if k == 5
            else np.array({6: [-10, -3, -5], 7: [-8, -4, -4], 8: [-1, -12, 1]}[k])
        )
        pos = old if k == 5 else hand + D * (12 if k == 8 else 8)
        tr["ExtractionArrow", "translation"][k] = pos / px
        tr["ExtractionArrow", "rotation"][k] = Rotation.from_matrix(
            align([0, 1, 0], D)
        ).as_quat()


def run(src, dst):
    if src.stem != "Soldier B00" or src.resolve() == dst.resolve():
        raise ValueError("Use Soldier B00 and a separate output")
    dst.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        path = Path(tmp) / src.name
        articulate(src, path, solver=solve_arm, include_shoulder=True)
        result = path.parent / "native" / src.name
        result.parent.mkdir()
        refit(
            path,
            result,
            only={"ExtractingArrowSword", "ExtractingArrowUpright"},
            hook=arrow,
            isolated=True,
        )
        if hits := audit(result):
            raise ValueError(f"Intersecting hands: {hits[:5]}")
        result.replace(dst)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    args = p.parse_args()
    run(args.src, args.dst)
