"""Curve the crossbowman's fingers and solve the palm contact in stock space."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import unit
from batches import height, reference_height
from carryfit import subset
from crossbow_recovery import _world
from passenger_gear import reach_arm
from pixel_guard import _snapshot, rejected
from repair_cast import refit, save
from shape_fit import store

START = 2.65
RADIUS = 1.95
SIDES = (("Right", -1), ("Left", 1))


def curl(points):
    """Wrap the distal hand around a cylinder, preserving the wrist tangent."""
    x, y, z = points.T
    theta = (x - START) / RADIUS
    c, s = np.cos(theta), np.sin(theta)
    factor = 1 - y / RADIUS
    if np.any(factor < 0.2) or np.any(theta > np.pi):
        raise ValueError("Hand outside calibrated bend radius")
    local = np.tile(np.eye(3), (len(x), 1, 1))
    local[:, 0, 0] = c * factor
    local[:, 1, 0] = s * factor
    local[:, 0, 1] = -s
    local[:, 1, 1] = c
    return np.column_stack(
        [START + (RADIUS - y) * s, RADIUS - (RADIUS - y) * c, z]
    ), local


def center(sign):
    return np.array([START, RADIUS, -1.3 * sign])


def curve_mesh(src, dst):
    a, doc = subset(src, ("WaitingUpright",))
    b = a.transforms()
    px = height(src.stem) / reference_height(a.a.asset.extras, np.ptp(a.v[:, 1]))
    v = a.v.copy()
    gradient = np.tile(np.eye(3), (len(v), 1, 1))
    bases = {}
    for side, sign in SIDES:
        if side + "Grasp" in a.names:
            raise ValueError("Use an unmodified hand mesh")
        j = list(a.ids).index(a.names[side + "Hand"])
        w = np.where(a.j == j, a.w, 0).sum(1)
        pivot = b[a.ids[j], :3, 3]
        u = (a.v - pivot) * px
        # The longest principal axis points down the fingers in the rest pose.
        # Resolve eigenvector sign ambiguity using the inward palm direction.
        pca = np.linalg.eigh(np.cov(u[w > 0.5].T))[1]
        forward = pca[:, 2]
        inward = pca[:, 0]
        if forward[1] > 0:
            forward = -forward
        if inward[0] * sign > 0:
            inward = -inward
        basis = np.array([forward, inward, np.cross(forward, inward)]).T
        bases[side] = basis
        sel = (w > 0.12) & (u @ forward > START)
        if (
            not sel.any()
            or (np.any(sel[a.faces], axis=1) & np.any(w[a.faces] <= 0.12, axis=1)).any()
        ):
            raise ValueError("Discontinuous finger region")
        bent, local = curl(u[sel] @ basis)
        v[sel] = pivot + bent @ basis.T / px
        gradient[sel] = basis @ local @ basis.T
    store(dst, a, doc, v, gradient)
    return bases


def solve_rotation(basis, center, wrist, rot, axial, weight, regularization):
    z = rot[:, 2]
    projection = np.diag([1.0, 1.0, weight]) @ rot.T
    for _ in range(5):
        arm = basis @ center
        jac = projection @ np.cross(np.eye(3), arm).T
        step = -jac.T @ np.linalg.solve(
            jac @ jac.T + regularization * np.eye(3),
            projection @ (wrist + arm - axial * z),
        )
        step /= max(1, np.linalg.norm(step) / 0.17)
        basis = Rotation.from_rotvec(step).as_matrix() @ basis
    return basis


def grasp(
    actor,
    tr,
    i,
    world,
    bind,
    scale,
    side,
    sign,
    basis,
    rot,
    origin,
    action,
    n,
    weight,
    regularization,
):
    size, px = scale
    hand = actor.names[side + "Hand"]
    forearm = actor.names[side + "ForeArm"]
    wrist = (world[hand, :3, 3] - origin) * px
    direction = unit(world[hand, :3, 3] - world[forearm, :3, 3])
    z = rot[:, 2]
    axial = np.clip(z @ (wrist + 1.8 * direction), -6.8, 6.8)
    frame = world[hand, :3, :3] @ np.linalg.solve(bind[hand, :3, :3], basis)
    # Allow more sliding along the stock while the shoulders turn.
    if action == "LookingLeftAlerted":
        weight = 0.52
    frame = solve_rotation(
        frame, center(sign), wrist, rot, axial, weight, regularization
    )
    offset = frame @ center(sign)
    axial = np.clip(0.7 * ((wrist + offset) @ z) + 0.3 * axial, -7.0, 7.0)
    target = origin + (axial * z - offset) / px
    # Subpixel support shifts keep the wrist continuous at the upright
    # and alerted stance boundaries, inside the thickness of the stock.
    if sign == 1:
        if action == "TransitionClimbingLadderDownWaitingUprightAlerted" and i == n - 1:
            target += np.array([-0.45, 0.0, 0.20]) / px
        if (action == "TransitionEquipBow" and i == 0) or (
            action == "TransitionUnequipBow" and i == n - 1
        ):
            target += np.array([0.92, 0.17, 0.0]) / px
    # arm_pose aims the full forearm plus extrapolated palm.
    for _ in range(2):
        fore = world[forearm, :3, 3]
        reach_arm(
            actor,
            tr,
            i,
            world,
            bind,
            size,
            side,
            target + unit(target - fore) * 0.032 * size,
        )
        world = _world(actor, tr, i)
    local = Rotation.from_matrix(
        np.linalg.solve(world[forearm, :3, :3], frame @ basis.T @ bind[hand, :3, :3])
    )
    # Split axial twist smoothly. The sine avoids a discontinuity when
    # equivalent quaternions switch sign near a half turn.
    axis = unit(np.array(actor.nodes[hand].translation))
    prior = Rotation.from_quat(tr[side + "Hand", "rotation"][i])
    q = (local * prior.inv()).as_quat(canonical=True)
    theta = 2 * np.arctan2(axis @ q[:3], q[3])
    twist = Rotation.from_rotvec(axis * np.sin(theta) * 0.40)
    track = tr[side + "ForeArm", "rotation"]
    track[i] = (Rotation.from_quat(track[i]) * twist).as_quat()
    tr[side + "Hand", "rotation"][i] = (twist.inv() * local).as_quat()


def run(src, out, weight=0.7, regularization=12.0):
    if not src.stem.startswith("Crossbowman") or out.resolve() == src.parent.resolve():
        raise ValueError("Use a crossbowman bank and a separate output directory")
    out.mkdir(parents=True, exist_ok=True)
    dest = out / src.name
    _, spans, _, _, props, *_ = _snapshot(src, src.stem)
    visible, gaps, _, _ = props["Crossbow"]
    with TemporaryDirectory(dir=out) as tmp:
        curved = Path(tmp) / src.name
        bases = curve_mesh(src, curved)

        def apply(bank, c, actor, tr, original):
            if ("Crossbow", "scale") not in tr:
                return
            idx = spans[c.name].start
            size = reference_height(actor.a.asset.extras, np.ptp(actor.v[:, 1]))
            px = height(bank) / size
            bind = actor.transforms()
            n = len(c.extras["frames"])
            for i in range(n):
                if not visible[idx + i]:
                    continue
                world = _world(actor, tr, i)
                rot = Rotation.from_quat(tr["Crossbow", "rotation"][i]).as_matrix()
                origin = tr["Crossbow", "translation"][i]
                if c.name == "TransitionWaitingUprightWaitingAlerted" and i in (1, 3):
                    # Clear the curled fingers from the stock during the signal.
                    target = (
                        world[actor.names["RightHand"], :3, 3]
                        + np.array([-2.7, 1.0, 0.0]) / px
                    )
                    reach_arm(actor, tr, i, world, bind, size, "Right", target)
                    world = _world(actor, tr, i)
                for j, (side, sign) in enumerate(SIDES):
                    if gaps[idx + i, j] <= 4:
                        grasp(
                            actor,
                            tr,
                            i,
                            world,
                            bind,
                            (size, px),
                            side,
                            sign,
                            bases[side],
                            rot,
                            origin,
                            c.name,
                            n,
                            weight,
                            regularization,
                        )

        refit(curved, dest, hook=apply)
    model, doc = subset(dest, ("WaitingUpright",))
    bind = model.transforms()
    px = height(src.stem) / reference_height(
        model.a.asset.extras, np.ptp(model.v[:, 1])
    )
    for side, sign in SIDES:
        j = model.names[side + "Hand"]
        offset = np.linalg.solve(bind[j, :3, :3], bases[side] @ center(sign) / px)
        doc["nodes"][j].setdefault("children", []).append(len(doc["nodes"]))
        doc["nodes"].append({"name": side + "Grasp", "translation": offset.tolist()})
    save(dest, doc, model.data)
    return rejected(src.stem, src, dest)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--weight", type=float, default=0.7)
    p.add_argument("--regularization", type=float, default=12.0)
    args = p.parse_args()
    print(run(args.src, args.out, args.weight, args.regularization))
