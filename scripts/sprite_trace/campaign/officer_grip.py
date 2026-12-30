"""Use arm IK and calibrated finger curls for the officer's weapons.

The dominant arm follows the measured blade path. The other hand steadies
the scabbard while drawing and stays clear of the equipment when released.
"""

import numpy as np
from scipy.spatial.transform import Rotation

from guard_restore_hand import palm_frame
from guard_restore_ik import (
    advance,
    apply,
    arm,
    clearance,
    corrections,
    exp,
    grip_system,
    log,
    norm,
    preserve_motion,
    regularize,
    seed,
    transpose,
    turn,
    unit,
)
from officer_gear import draw_index, guard_seat, rotation, schedule
from stock_playback import world_matrices


def collect(a, d, tracks):
    """Pack only firm grips, padding both ends of a loop for the temporal solve."""
    pose = []
    records = []
    dt = []
    for c in d["animations"]:
        tr = tracks[c["name"]]
        mask = schedule(c, tr)
        if not mask.any():
            continue
        w = world_matrices(a, tr)
        keys = np.flatnonzero(mask > 0.999)
        pad = min(len(keys), 7) if c["extras"]["loop"] and len(keys) > 1 else 0
        use = keys[np.arange(-pad, len(keys) + pad) % len(keys)]
        span = slice(len(pose) + pad, len(pose) + pad + len(keys))
        records.append((c, tr, w, mask, keys, span))
        dt.extend([0, *np.ones(len(use) - 1)])
        pose.extend(w[use])
    return np.array(pose), records, np.array(dt[1:])


def fit(a, d, px, hands, tracks):
    """Fit the dominant hand to every visible sword and key it at the solved grasp."""
    rig = hands["Right"]
    world, records, cont = collect(a, d, tracks)
    nodes, anchors, bases, rest = arm(a, "Right", world, px)
    us = world[:, a.names["Sword"]]
    directions = unit(us[:, :3, 1])
    goal = us[:, :3, 3] * px
    seg = np.empty_like(anchors)
    seg[:, :-1] = apply(transpose(bases[:, :-1]), np.diff(anchors, axis=1))
    seg[:, 3] = rig.center

    pose = seed(anchors, bases, seg, rig.center, rig.axis, goal, directions, rest, 0.22)
    plane = np.eye(3) - directions[:, :, None] * directions[:, None, :]
    n = len(world)
    w = np.repeat([19, 1.1, 0.86, 0.75], 3)
    continuity = cont[:, None] * np.repeat([1.5, 1.05, 1.0, 0.75], 3)
    along = unit(seg[:, 2])
    for step in range(56):
        ext, off, miss, J, g = grip_system(
            pose, seg, anchors, goal, directions, rig.axis, plane
        )
        blocks = np.tile(np.diag(w + 2.0), (n, 1, 1))
        rhs = np.zeros((n, 12))
        coupling = continuity * 9.0
        regularize(blocks, rhs, pose, bases, ext, rest, along, coupling, w)
        clearance(blocks, rhs, pose, ext, off, miss, directions)
        f = 0.34 if step < 8 else 1.5 if step < 18 else 7.5 if step < 31 else 26.0
        J[:, 3:] *= 2.75
        g[:, 3:] *= 2.75
        jt = transpose(J) * f
        blocks += jt @ J
        rhs += apply(jt, g)
        pose = advance(pose, blocks, rhs, coupling, 0.16, 0.43)

    assignments = list(corrections(nodes, bases, pose))
    center = anchors[:, 0] + apply(pose, seg).sum(1)
    axis = pose[:, 3] @ rig.axis
    out = {}
    for c, tr, w, mask, keys, span in records:
        use = np.append(mask, mask[0 if c["extras"]["loop"] else -1])
        changes = {}
        for node, delta in assignments:
            adjust = np.column_stack(
                [np.interp(np.arange(len(use)), keys, v) for v in delta[span].T]
            )
            key = (a.nodes[node].name, "rotation")
            changes[key] = (
                Rotation.from_quat(tr[key])
                * Rotation.from_rotvec(adjust * use[:, None])
            ).as_quat()
        for b, bend in rig.bends:
            changes[d["nodes"][b]["name"], "rotation"] = Rotation.from_rotvec(
                use[:, None] * bend
            ).as_quat()
        t = tr["Sword", "translation"].copy()
        q = tr["Sword", "rotation"].copy()
        t[keys] = center[span] / px
        q[keys] = (
            Rotation.from_rotvec(turn(directions[span], axis[span]))
            * Rotation.from_quat(q[keys])
        ).as_quat()
        changes["Sword", "translation"] = t
        changes["Sword", "rotation"] = q
        out[c["name"]] = changes
    return out


def brace(c):
    """Positive closes around the pommel or arrow, negative steadies the case."""
    name = c["name"]
    n = len(c["extras"]["frames"])
    if name == "ExtractingArrowSword":
        return np.array([0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 0.0, 0.0])
    if name in ("WaitingAlerted", "LookingLeftAlerted", "LookingRightAlerted"):
        return np.ones(n)
    step = draw_index(name)
    if step is not None:
        res = np.array([1.0, -1.0, -1.0, -1.0, -1.0, -0.45, 0.0, 0.0])[step]
        if name == "TransitionCharging":
            res[:4] = 0.0
        return res
    return np.zeros(n)


def free_arm(a, d, px, rig, tracks):
    """Fit the free hand to its contact target or move it clear of the belt."""
    wrows = []
    seq = []
    clips = []
    g = []
    blade = []
    for c in d["animations"]:
        tr = tracks[c["name"]]
        if ("Scabbard", "rotation") not in tr:
            continue
        w = world_matrices(a, {key: v for key, v in tr.items() if key[0] in a.names})
        n = len(w) - 1
        pad = min(3, n) if c["extras"]["loop"] and n > 1 else 0
        use = np.arange(-pad, n + pad) % n
        t = slice(len(wrows) + pad, len(wrows) + pad + n)
        clips.append((c, tr, t))
        wrows.extend(w[use])
        g.extend(brace(c)[use])
        blade.extend(guard_seat(c)[use] > 0.01)
        seq.extend([0, *np.ones(len(use) - 1)])
    world = np.array(wrows)
    g = np.array(g)
    n = len(world)
    nodes, anchors, bases, rest = arm(a, "Left", world, px)
    seg = np.empty_like(anchors)
    seg[:, :-1] = apply(transpose(bases[:, :-1]), np.diff(anchors, axis=1))
    seg[:, 3] = rig.center
    # Broaden the left grip for the leather case, whose oval section is about twice that of the hilt.
    caped = "RightCapeFootPanel" in a.names
    sleeve = np.array(
        [0.180534, -0.4, -0.385698, 0.7, -0.17323, 0.857148, 0.426165]
        if caped
        else [0.055719, -0.4, -0.4, 0.7, -0.115397, 0.910597, 0.137218]
    )
    basis = rotation(a.transforms()[a.names["LeftHand"]]).T @ palm_frame("Left")
    seg[g < 0.0, 3] += basis[:, :2] @ sleeve[5:7]
    holder = world[:, a.names["Scabbard"]]
    ready = np.array(blade) & (
        np.linalg.norm(world[:, a.names["Sword"], :3, 1], axis=1) > 0.1
    )
    shown = np.linalg.norm(holder[:, :3, 1], axis=1) > 0.1
    qp = holder[:, :3, 3] * px
    qy = unit(holder[:, :3, 1])
    qx = unit(holder[:, :3, 0])
    qz = np.cross(qx, qy)
    targets = (
        qp
        + qy * np.where(g > 0.0, 4.45, -3.8)[:, None]
        + qz * np.where(g > 0.0, 0.02, 0.04)[:, None]
    )
    active = abs(g) > 0.01
    directions = qy.copy()
    if "ExtractionArrow" in a.names:
        shaft = world[:, a.names["ExtractionArrow"]]
        branch = active & (np.linalg.norm(shaft[:, :3, 1], axis=1) > 0.05)
        forward = -unit(shaft[:, :3, 1])
        targets[branch] = (shaft[:, :3, 3] * px + forward * 9.5)[branch]
        directions[branch] = forward[branch]
    pose = bases.copy()
    pose[active] = seed(
        anchors[active],
        bases[active],
        seg[active],
        rig.center,
        rig.axis,
        targets[active],
        directions[active],
        rest,
        0.22,
    )
    plane = np.eye(3) - directions[:, :, None] * directions[:, None, :]
    weights = np.repeat([32.0, 3.8, 2.1, 2.7], 3)
    coupling = np.array(seq[1:])[:, None] * np.repeat([18.0, 9.0, 8.0, 6.0], 3)
    coupling *= np.where((active[:-1] == active[1:])[:, None], 1.0, 0.04)
    sword = world[:, a.names["Sword"]]
    exposed = (~ready) & (np.linalg.norm(sword[:, :3, 1], axis=1) > 0.05) & ~active
    swordp = sword[:, :3, 3] * px
    swordy = unit(sword[:, :3, 1])
    direction = unit(
        (world[:, a.names["Hips"]] @ np.linalg.inv(a.transforms()[a.names["Hips"]]))[
            :, :3, 0
        ]
    )
    for step in range(32):
        ext, _off, _miss, J, goal = grip_system(
            pose, seg, anchors, targets, directions, rig.axis, plane
        )
        blocks = np.tile(np.diag(weights + 1.5), (n, 1, 1))
        rhs = np.zeros((n, 12))
        preserve_motion(blocks, rhs, pose, bases, coupling, weights)
        # Keep the left hand on the pommel at attention and support the case during the draw.
        if active.any():
            factor = (
                0.28 if step < 8 else 1.5 if step < 16 else 5.0 if step < 24 else 14.0
            ) * abs(g)
            J[:, 3:] *= 1.5
            goal[:, 3:] *= 1.5
            jt = transpose(J) * factor[:, None, None]
            blocks += jt @ J
            rhs += apply(jt, goal)
        centers = anchors[:, 0, None, :] + np.cumsum(ext, axis=1)
        joints = np.concatenate([anchors[:, :1, :], centers[:, :3, :]], axis=1)
        for bone, t, radius in [
            (1, 0.82, 2.55),
            (2, 0.18, 2.55),
            (2, 0.5, 2.46),
            (2, 0.82, 2.23),
            (3, 0.0, 1.96),
            (3, 0.47, 1.77),
            (3, 0.92, 1.73),
            (3, 1.33, 1.53),
            (3, 1.58, 1.3),
        ]:
            p = joints[:, bone] + t * ext[:, bone]
            for origin, axis, limits, width, enable in [
                (qp, qy, (-24.0, 0.25), 1.07, shown),
                (qp, qx, (-3.3, 3.3), 0.67, ready),
                (qp, qy, (0.2, 8.0), 0.92, ready),
                (swordp, swordy, (-4.0, 27.4), 1.12, exposed),
            ]:
                dist = ((p - origin) * axis).sum(1, keepdims=True)
                closest = origin + axis * dist.clip(*limits)
                radial = p - closest
                depth = (radius + width - norm(radial)[:, 0]).clip(0.0)
                ids = np.flatnonzero(enable & (depth > 0) & (~active | (bone <= 2)))
                if not len(ids):
                    continue
                delta = unit(radial[ids])
                # Unbend an elbow away from the belt. Avoid driving it further into the body.
                outward = direction[ids]
                near = ((p[ids] - qp[ids]) * outward).sum(1)
                flip = (
                    (near > -2.25)
                    & ((delta * outward).sum(1) < -0.3)
                    & (depth[ids] > 0.75)
                )
                delta[flip] = outward[flip]
                jac = np.cross(p[ids, None] - joints[ids, : bone + 1], delta[:, None])
                row = (jac[:, :, None, :] @ pose[ids, : bone + 1]).reshape(len(ids), -1)
                K = row.shape[1]
                wt = 0.85 if step < 14 else 3.8
                blocks[ids, :K, :K] += wt * row[:, :, None] * row[:, None, :]
                rhs[ids, :K] += wt * row * depth[ids, None]
        pose = advance(pose, blocks, rhs, coupling, 0.15, 0.47)
    edits = list(corrections(nodes, bases, pose))

    for c, tr, span in clips:
        use = np.minimum(1.0, np.where(active[span], abs(g[span]), 1.0))
        for node, delta in edits:
            key = (a.nodes[node].name, "rotation")
            q = tr[key]
            q[:-1] = (
                Rotation.from_quat(q[:-1])
                * Rotation.from_rotvec(delta[span] * use[:, None])
            ).as_quat()
        bend = np.where(g[span] < 0.0, -g[span], g[span])
        for i, (node, angle) in enumerate(rig.bends):
            key = (d["nodes"][node]["name"], "rotation")
            if np.any(bend):
                rotation0 = bend[:, None] * angle
                rotation0[g[span] < 0.0] -= (bend[g[span] < 0.0] * sleeve[i])[
                    :, None
                ] * rig.axis
                tr[key] = Rotation.from_rotvec(
                    np.vstack([rotation0, rotation0[-1]])
                ).as_quat()


def guide_arrow(tracks, px):
    """Follow the shaft during the pull. The last sword key returns to guard."""
    tr = tracks["ExtractingArrowSword"]
    s = "ExtractionArrow"
    p = tr[s, "translation"]
    q = tr[s, "rotation"]
    size = tr[s, "scale"]
    size[8] = 0.0
    # Position the hand on the existing shaft from the pull to release.
    for i, tip, tail in [
        (4, [2.0, 40.0, 1.0], [18.0, 45.0, 1.0]),
        (5, [5.0, 43.0, 4.0], [20.0, 39.0, 9.0]),
        (6, [7.0, 45.0, -8.0], [20.0, 41.0, 2.0]),
        (7, [1.0, 30.0, -6.0], [17.0, 31.0, 0.0]),
    ]:
        v = np.asarray(tip) - np.asarray(tail)
        p[i] = np.asarray(tip) / px
        old = Rotation.from_quat(q[i])
        rotation0 = (
            exp(turn(old.as_matrix()[None, :, 1], unit(v[None])))[0] @ old.as_matrix()
        )
        q[i] = Rotation.from_matrix(rotation0).as_quat()


def pull(a, d, tr, px, rig):
    """Close the free right hand on the short upright arrow pull."""
    obj = "ExtractionArrow"
    w = world_matrices(a, tr)
    keys = np.arange(5, 8)
    base = w[keys]
    nodes, anchors, bases, rest = arm(a, "Right", base, px)
    raw = base[:, a.names[obj]]
    direction = -unit(raw[:, :3, 1])
    target = raw[:, :3, 3] * px + np.array([5.8, 4.7, 5.6])[:, None] * direction
    seg = np.empty_like(anchors)
    seg[:, :-1] = apply(transpose(bases[:, :-1]), np.diff(anchors, axis=1))
    seg[:, 3] = rig.center

    def try_pose(sign):
        axis = direction * sign
        pose = seed(anchors, bases, seg, rig.center, rig.axis, target, axis, rest, 0.22)
        coupling = np.tile(np.repeat([6.0, 5.0, 4.0, 3.0], 3), (len(pose) - 1, 1))
        weight = np.repeat([19, 1.1, 0.86, 0.75], 3)
        plane = np.eye(3) - axis[:, :, None] * axis[:, None, :]
        for j in range(46):
            ext, _off, _miss, J, g = grip_system(
                pose, seg, anchors, target, axis, rig.axis, plane
            )
            blocks = np.tile(np.diag(weight + 1.5), (len(keys), 1, 1))
            rhs = np.zeros((len(keys), 12))
            regularize(
                blocks, rhs, pose, bases, ext, rest, unit(seg[:, 2]), coupling, weight
            )
            gain = 0.78 if j < 12 else 4.2 if j < 27 else 25.0
            jt = transpose(J) * gain
            pose = advance(
                pose, blocks + jt @ J, rhs + apply(jt, g), coupling, 0.18, 0.52
            )
        drift = anchors[:, 0] + apply(pose, seg).sum(1) - target
        angle = norm(turn(pose[:, 3] @ rig.axis, axis))
        wrist = norm(log(transpose(pose[:, 3]) @ pose[:, 2] @ rest))
        return (
            float(np.sum(drift**2) + np.sum((angle * 4.0) ** 2) + np.sum(wrist**2)),
            pose,
            sign,
        )

    _, pose, sign = min((try_pose(1), try_pose(-1)), key=lambda t: t[0])
    for i, delta in corrections(nodes, bases, pose):
        key = (a.nodes[i].name, "rotation")
        tr[key][keys] = (
            Rotation.from_quat(tr[key][keys]) * Rotation.from_rotvec(delta)
        ).as_quat()
    for i, angle in rig.bends:
        curl = np.array([0.0, 0.0, 0.0, 0.0, 0.2, 1.0, 1.0, 1.0, 0.14, 0.0, 0.0])
        tr[d["nodes"][i]["name"], "rotation"] = Rotation.from_rotvec(
            curl[:, None] * angle
        ).as_quat()
    current = anchors[:, 0] + apply(pose, seg).sum(1)
    actual = pose[:, 3] @ rig.axis * sign
    tr[obj, "translation"][keys] = (
        current - actual * np.array([5.8, 4.7, 5.6])[:, None]
    ) / px
    q = tr[obj, "rotation"][keys]
    tr[obj, "rotation"][keys] = (
        Rotation.from_rotvec(turn(direction, actual)) * Rotation.from_quat(q)
    ).as_quat()
