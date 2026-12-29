"""Fit the carried staff and both elbow paths together during fast swings."""

import numpy as np
from scipy.spatial.transform import Rotation

from guard_restore_ik import (
    apply,
    arm,
    corrections,
    coupled_solve,
    exp,
    log,
    norm,
    skew,
    transpose,
    unit,
)
from guard_restore_playback import insert
from john_restore_playback import active_intervals, align, contact, geometry, sample
from stock_playback import world_matrices


def optimize(a, w, px, active, t, ids):
    n = len(w)
    staff = w[:, a.names["Staff"]]
    axis = unit(staff[:, :3, 1])
    start = staff[:, :3, 3] * px
    sides = ["Right", "Left"]
    data = []
    for side in sides:
        nodes, anchors, bases, _ = arm(a, side, w, px)
        center, tangent = geometry(a, side)
        ext = np.concatenate(
            [np.diff(anchors, axis=1), (bases[:, 3] @ center)[:, None]], axis=1
        )
        point = anchors[:, 0] + ext.sum(1)
        station = ((point - start) * axis).sum(1, keepdims=True)
        data.append((nodes, anchors, bases, center, tangent, ext, station))
    joints = [
        "Head",
        "neck",
        "Spine02",
        "Spine01",
        "Spine",
        "Hips",
        "LeftUpLeg",
        "RightUpLeg",
    ]
    body = w[:, [a.names[s] for s in joints]][:, :, :3, 3] * px
    # The head joint is at the base of the skull. Use the actual centroid
    # of the head, not the joint, as the center of the upper contact sphere.
    node = a.names["Head"]
    index = a.ids.index(node)
    local = a.inv[index] @ a.coords[
        a.j[np.arange(len(a.v)), a.w.argmax(1)] == index
    ].mean(0)
    body[:, 0] = (w[:, node, :3] @ local) * px
    legs = (
        body[:, 6:8]
        + w[:, [a.names[s] for s in ["LeftLeg", "RightLeg"]]][:, :, :3, 3] * px
    ) * 0.5
    body = np.concatenate([body, legs], axis=1)
    radii = np.array([7.2, 6.8, 9.8, 9.8, 9.1, 8.9, 6.1, 6.1, 5.2, 5.2])
    # State has 3 translation and 3 orientation components for the staff,
    # then world-space joint increments for each upper limb.
    weights = np.repeat([1.0, 20.0, 16.0, 7.0, 6.0, 12.0, 16.0, 7.0, 6.0, 12.0], 3)
    x = np.zeros((n, 30))
    eye = np.eye(3)
    free = ~active.any(1)
    original = np.diag(weights**2)
    fidelity = np.ones(n)
    fidelity[ids] = 24.0
    for it in range(24):
        coupled = np.broadcast_to(weights**2 * 50, (n - 1, 30)).copy()
        coupled *= np.maximum(1.0, 0.008 / np.diff(t))[:, None] ** 2
        blocks = np.broadcast_to(original, (n, 30, 30)).copy()
        rhs = -(weights**2) * x
        blocks *= fidelity[:, None, None]
        rhs *= fidelity[:, None]
        blocks[free] *= 100.0
        delta = np.diff(x, axis=0) * coupled
        rhs[:-1] += delta
        rhs[1:] -= delta
        blocks[:-1] += eye30 * coupled[:, None, :]
        blocks[1:] += eye30 * coupled[:, None, :]
        o = start + x[:, :3]
        d = apply(exp(x[:, 3:6]), axis)

        def constraint(jac, residual, scale, blocks=blocks, rhs=rhs):
            jp = jac * scale
            blocks[:] += transpose(jp) @ jp
            rhs[:] += apply(transpose(jp), residual * scale)

        def avoid(pos, radius, jac=None, o=o, d=d):
            # d/dq of signed distance to the finite cylinder. The closest
            # station is constant to first order at an interior minimum.
            diff = o[:, None] - pos
            station = np.clip((-diff * d[:, None]).sum(2, keepdims=True), -40, 40)
            r = diff + station * d[:, None]
            normal = unit(r)
            gap = np.maximum(radius - norm(r)[..., 0], 0.0)
            J = np.zeros((*gap.shape, 30))
            J[:, :, :3] = normal
            J[:, :, 3:6] = np.cross(station * d[:, None], normal)
            if jac is not None:
                J[:] -= (normal[:, :, None] @ jac)[:, :, 0]
            J *= (gap > 0)[:, :, None]
            constraint(J, gap, 14.0)

        avoid(body, radii)
        for h, (_, anchors, bases, center, tangent, ext, station) in enumerate(data):
            k = 6 + 12 * h
            rot = exp(x[:, k : k + 12].reshape(n, 4, 3))
            lengths = apply(rot, ext)
            point = anchors[:, 0] + lengths.sum(1)
            hand = rot[:, 3] @ bases[:, 3] @ tangent
            goal = o + station * d
            jac = np.zeros((n, 3, 30))
            jac[:, :, :3] = -eye
            jac[:, :, 3:6] = skew(station * d)
            jac[:, :, k : k + 12] = (
                -skew(lengths).transpose(0, 2, 1, 3).reshape(n, 3, 12)
            )
            lengths_jac = jac[:, :, k : k + 12].copy()
            mask = active[:, h, None, None]
            jac *= mask
            constraint(jac, goal - point, 14.0 if it < 16 else 65.0)
            jac[:] = 0
            jac[:, :, 3:6] = skew(d)
            jac[:, :, k + 9 : k + 12] = -skew(hand)
            constraint(jac * mask, d - hand, 75.0 if it < 16 else 320.0)
            fractions = np.array(
                [
                    [1, 0.0, 0, 0],
                    [1, 0.4, 0, 0],
                    [1, 0.74, 0, 0],
                    [1, 1, 0, 0],
                    [1, 1, 0.35, 0],
                    [1, 1, 0.72, 0],
                    [1, 1, 1, 0],
                ]
            )
            positions = anchors[:, None, 0] + fractions @ lengths
            arm_jac = np.zeros((n, len(fractions), 3, 30))
            arm_jac[:, :, :, k : k + 12] = (
                lengths_jac[:, None] * np.repeat(fractions, 3, axis=1)[None, :, None]
            )
            avoid(positions, np.array([5.0, 4.8, 4.2, 4.3, 4.2, 4.0, 3.2]), arm_jac)
        dx = coupled_solve(blocks, rhs, coupled)
        factor = np.maximum(
            1.0, np.max(np.abs(dx) * weights, axis=1, keepdims=True) / 2.5
        )
        step = dx / factor * 0.77
        x[:, :3] += step[:, :3]
        x[:, 3:] = log(
            exp(step[:, 3:].reshape(n, 9, 3)) @ exp(x[:, 3:].reshape(n, 9, 3))
        ).reshape(n, -1)
    return x, data


eye30 = np.eye(30)


def correct(a, w, tr, px, active, t, ids):
    x, data = optimize(a, w, px, active, t, ids)
    n = len(w)
    spin = Rotation.from_rotvec(x[:, 3:6])
    o = tr["Staff", "translation"] * px + x[:, :3]
    q = spin * Rotation.from_quat(tr["Staff", "rotation"])
    q = untwist(q)
    result = {("Staff", "translation"): o / px, ("Staff", "rotation"): q.as_quat()}
    d = q.as_matrix()[:, :, 1]
    for h, (nodes, anchors, bases, center, tangent, ext, station) in enumerate(data):
        k = 6 + 12 * h
        rot = exp(x[:, k : k + 12].reshape(n, 4, 3))
        pose = rot @ bases
        joints = anchors.copy()
        joints[:, 1:] = joints[:, :1] + np.cumsum(apply(rot[:, :3], ext[:, :3]), axis=1)
        mask = active[:, h]
        if mask.any():
            pose[mask] = align(
                joints[mask],
                pose[mask],
                center,
                tangent,
                (o + station * d)[mask],
                d[mask],
            )
        for node, delta in corrections(nodes, bases, pose):
            key = (a.nodes[node].name, "rotation")
            result[key] = (
                Rotation.from_quat(tr[key]) * Rotation.from_rotvec(delta)
            ).as_quat()
    return result


def untwist(q):
    """Transport a circular staff around its swing without arbitrary axial roll."""
    # The Y-axis twist of each relative quaternion can be subtracted
    # cumulatively in shaft-local coordinates, leaving just the swing.
    relative = (q[:-1].inv() * q[1:]).as_quat()
    angle = 2 * np.arctan2(relative[:, 1], relative[:, 3])
    return q * Rotation.from_euler("y", -np.r_[0.0, np.cumsum(angle)][:, None])


def refine(a, px, t, tr, inter):
    """Bisect only where interpolated palm contact was lost after clearance."""
    for _ in range(8):
        middle = sample(tr, inter)
        w = world_matrices(a, middle)
        selected = np.zeros(len(w), bool)
        for side in ("Right", "Left"):
            keys = active_intervals(tr, side)
            if not len(keys):
                continue
            drift, tilt, nodes, args = contact(a, side, w[keys], px)
            needs = (drift > 0.099) | (tilt > 0.02)
            if not needs.any():
                continue
            ids = keys[needs]
            selected[ids] = True
            anchors, bases, center, tangent, targets, direction, _ = args
            pose = align(
                anchors[needs],
                bases[needs],
                center,
                tangent,
                targets[needs],
                direction[needs],
            )
            for node, delta in corrections(nodes, bases[needs], pose):
                q = middle[a.nodes[node].name, "rotation"]
                q[ids] = (
                    Rotation.from_quat(q[ids]) * Rotation.from_rotvec(delta)
                ).as_quat()
        if not selected.any():
            return t, tr
        t = insert(t, (t[:-1] + t[1:]) * 0.5, selected)
        tr = {k: insert(v, middle[k], selected) for k, v in tr.items()}
    raise ValueError("Staff refinement failed to converge")
