"""Reduce severe wrist folds after arm_twist while retaining the original grip line.

From output/cast, run wrist_posture.py source/Bank.glb output/Bank.glb.
Keep the bank name as the filename. Only calibrated grips and selected
open-handed officer gestures are eligible. The prop tracks stay unchanged.
"""

import argparse
from pathlib import Path

import numpy as np
from arm_twist_skin import ArmEdges
from guard_restore_ik import exp, log, norm, transpose, turn, unit
from scipy.optimize import minimize


def bend(r, rest):
    return np.arccos(
        np.clip(1.0 - 0.25 * np.sum((r - rest) ** 2, axis=(-2, -1)), -1.0, 1.0)
    )


def rotate(x, y):
    return exp(turn(unit(x), unit(y)))


def pose(r, segments, contact):
    upper = r[:, 0]
    fore = upper @ r[:, 1]
    elbow = upper @ segments[0]
    wrist = elbow + fore @ segments[1]
    palm = fore @ r[:, 2]
    return elbow, wrist, wrist + palm @ contact[0], palm @ contact[1]


def repose(r, rest, segments, contact, u):
    """Rotate about the handle, swivel the elbow, then balance forearm roll."""
    center, axis, free = contact
    upper = r[:, 0]
    fore = upper @ r[:, 1]
    palm = fore @ r[:, 2]
    elbow, wrist, grasp, _ = pose(r, segments, contact)
    direction = log(transpose(r[:, 2]) @ rest[2]) if free else axis
    hand = palm @ exp(u[:, :1] * direction)
    dest = grasp - hand @ center
    # Use the intersection of the upper-arm and forearm spheres. Transport
    # the original elbow plane along the shortest swing to avoid pole flips.
    a, b = norm(segments)[:, 0]
    dist = norm(dest).clip(abs(a - b) + 1e-6, a + b - 1e-6)
    along = (dist**2 + a * a - b * b) / (2 * dist)
    radius = np.sqrt(np.maximum(0, a * a - along**2))
    ray = unit(dest)
    # A perfectly straight arm has no swivel plane. Preserve a deterministic
    # orientation in that limit, including when a later sample bends it.
    old = unit(wrist)
    radial = elbow - old * (elbow * old).sum(1, keepdims=True)
    radial = np.where(
        norm(radial) > 1.0e-6, radial, np.cross(old, np.eye(3)[np.abs(old).argmin(1)])
    )
    radial = unit(radial)
    swing = exp(ray * u[:, 1:2]) @ rotate(wrist, dest)
    goal = ray * along + radius * (swing @ radial[..., None])[..., 0]
    delta = ray * dist - goal
    up = exp(unit(goal) * u[:, 3:4]) @ rotate(elbow, goal) @ upper
    low = exp(unit(delta) * u[:, 2:3]) @ rotate(wrist - elbow, delta) @ fore
    out = np.stack([up, transpose(up) @ low, transpose(low) @ hand], axis=1)
    out[~u.any(1)] = r[~u.any(1)]
    return out


def affine(r, seg, px):
    up = r[:, 0]
    low = up @ r[:, 1]
    elbow = up @ seg[0] / px
    pivot = np.stack([np.zeros_like(elbow), elbow, elbow + low @ seg[1] / px], axis=1)
    return (
        np.concatenate(
            [np.stack([up, low, low @ r[:, 2]], axis=1), pivot[..., None]], axis=-1
        )
        .transpose(0, 2, 1, 3)
        .reshape(len(r), 3, 12)
    )


def strain_basis(a, side, w, surface, px, limit=224):
    """Factor weighted edge vectors into three rigid blocks and a residual."""
    take = np.linspace(
        0, len(surface.edges) - 1, min(len(surface.edges), limit), dtype=int
    )
    nodes = [a.names[side + x] for x in ("Arm", "ForeArm", "Hand")]
    group = surface.group.copy()
    group[
        np.isin(
            surface.nodes,
            [
                i
                for n, i in a.names.items()
                if n.startswith(side + "Curl") or i == nodes[2]
            ],
        )
    ] = 2
    body = w[:, a.names[side + "Shoulder"], :3, :3]
    basis = unit(body.transpose(0, 2, 1))
    pivot = w[:, nodes[0], :3, 3]
    residual = np.zeros((len(w), 3, len(take)))
    parts = []
    for g in range(-1, 3):
        which = group == g
        if not which.any():
            if g >= 0:
                parts.append(np.zeros((len(w), 4, len(take))))
            continue
        m = w[:, surface.nodes[which]]
        local = surface.local[take][:, which].reshape(len(take), -1)
        raw = m.transpose(0, 2, 1, 3).reshape(len(w), 4, -1) @ local.T
        origin = pivot if g < 0 else w[:, nodes[g], :3, 3]
        rot = basis if g < 0 else unit(w[:, nodes[g], :3, :3].transpose(0, 2, 1))
        rel = rot @ (raw[:, :3] - origin[:, :, None] * raw[:, 3:])
        if g < 0:
            residual = rel
        else:
            parts.append(np.concatenate([rel, raw[:, 3:]], axis=1))
    return np.concatenate(parts, axis=1), residual


def solve(r, rest, seg, contact, times, loop, px, skin):
    """Fit the grasp line and elbow cone, penalizing mesh stretch and abrupt changes."""
    src = r[:-1]
    prev = bend(src, rest)
    elbow, wrist, grasp, _ = pose(src, seg, contact)
    basis, residual = skin

    def strain(new):
        vec = affine(new, seg, px) @ basis + residual
        return np.mean((np.linalg.norm(vec, axis=1) - 1) ** 2, axis=1)

    starting = strain(src)

    def energy(x):
        new = repose(src, rest, seg, contact, x)
        el, wr, g, _ = pose(new, seg, contact)
        ang = bend(new, rest)
        violation = np.maximum(
            ang - np.maximum(np.radians([136, 136, 68]), prev * [1.0, 1.0, 0.0]), 0.0
        )
        local = (violation**2 * [16, 16, 6]).sum(1) + 0.14 * (x * x).sum(1)
        stress = strain(new) - starting
        return (
            local
            + 27 * stress
            + 30 * np.maximum(stress, 0)
            + 0.065 * norm(el - elbow)[:, 0] ** 2
            + 0.026 * norm(wr - wrist)[:, 0] ** 2
            + 180 * norm(g - grasp)[:, 0] ** 2
        )

    n = len(src)
    i = np.arange(n if loop else n - 1)
    j = (i + 1) % n
    coupling = (0.13 / np.maximum(np.diff(times)[i], 0.006))[:, None]

    def objective(flat):
        x = flat.reshape(n, 4)
        epsilon = np.eye(4) * 0.0001
        g = np.column_stack([(energy(x + d) - energy(x - d)) / 0.0002 for d in epsilon])
        motion = x[i] - x[j]
        g[i] += 2 * motion * coupling
        g[j] -= 2 * motion * coupling
        return energy(x).sum() + (motion**2 * coupling).sum(), g.ravel()

    allowed = prev[:, 2] > np.radians(67)
    if not loop and contact[2]:
        allowed[[0, -1]] = False
    scope = np.where(allowed[:, None], np.array([0.89, 0.65, 0.93, 0.8]), 0)
    bounds = np.column_stack([-scope.ravel(), scope.ravel()])
    opt = minimize(
        objective,
        np.zeros(4 * n),
        method="L-BFGS-B",
        jac=True,
        bounds=bounds,
        options={"maxiter": 30},
    )
    if not np.isfinite(opt.fun):
        raise ValueError("Nonfinite wrist fit")
    u = opt.x.reshape(-1, 4)
    return np.vstack([u, u[0 if loop else -1]])


def setup(a, bank, side, name, px):
    # The campaign adapters access the cast workspace. Keep the geometric
    # solver and its synthetic tests independent of all extracted assets.
    from duelist_grips import GRIPS as DUELIST
    from guard_restore_hand import palm_frame
    from john_restore_playback import geometry as staff_geometry
    from merry_restore import GRIPS as MERRY
    from restore_outlaws import GRIPS, geometry

    layouts = {**GRIPS, **DUELIST, **MERRY}
    free = False
    if bank.startswith(("Officer", "Officier")) or bank == "RobinTown":
        free = bank != "RobinTown" and name in (
            "TransitionWaitingUprightSpecial",
            "TransitionSpecialWaitingUpright",
            "WaitingUprightBoredRandom",
        )
        if not free and side != "Right" and bank != "RobinTown":
            return
        if side + "Grasp" not in a.names:
            return
        w = a.transforms()[a.names[side + "Hand"]]
        point = a.transforms()[a.names[side + "Grasp"], :3, 3] - w[:3, 3]
        center = unit(w[:3, :3].T) @ point * px
        if free:
            center *= 0.5
        axis = unit(np.linalg.solve(w[:3, :3], palm_frame(side)[:, 2]))
    elif bank == "LittleJohn":
        center, axis = staff_geometry(a, side)
    elif (bank, side) in layouts:
        center, axis = geometry(a, bank, side, layouts)
    else:
        return
    return center, axis, free


def refine(t, tr, im, keys, params, u):
    from arm_twist import matrix, quat
    from guard_restore_playback import insert
    from john_restore_playback import sample

    rest, seg, contact = params

    def apply(values, x):
        src = matrix(np.stack([values[k] for k in keys], axis=1))
        new = repose(src, rest, seg, contact, x)
        out = values.copy()
        q = quat(new)
        for k, v in zip(keys, q.transpose(1, 0, 2)):
            out[k] = v.astype("<f4")
        return out

    def centers(values):
        r = matrix(np.stack([values[k] for k in keys], axis=1))
        return pose(r, seg, contact)[2:]

    for _ in range(7):
        out = apply(tr, u)
        # A clipped reach can't retain the original grip. Reject it instead
        # of accepting a plausible angle with a floating weapon.
        if norm(centers(tr)[0] - centers(out)[0]).max() > 0.01:
            return None
        if contact[2]:
            return t, tr, out
        mid = sample(tr, im)
        sampleout = sample(out, im)

        p, v = centers(mid)
        x, y = centers(sampleout)
        split = (norm(p - x)[:, 0] > 0.044) | (norm(v - y)[:, 0] > 0.008)
        if not split.any():
            return t, tr, out
        tr = {k: insert(v, mid[k], split) for k, v in tr.items()}
        t = insert(t, (t[:-1] + t[1:]) * 0.5, split)
        u = insert(u, (u[:-1] + u[1:]) * 0.5, split)
    return None


def accepted(old, new, cost, value):
    """Never trade a milder wrist for worse skin strain or another severe joint."""
    limit = np.maximum(np.radians([152, 149]), old[:2] + np.radians(0.4))
    return (
        np.isfinite(value)
        and value <= cost
        and new[2] < old[2] - np.radians(2.0)
        and np.all(new[:2] <= limit)
    )


def clearance(region, a, w, side, px):
    from civilian_clearance import NORMALS

    skin = region.skin(a, w, px)
    hand = skin[5 if side == "Left" else 7] @ NORMALS.T
    palm = hand.min(1)
    return np.stack([(palm - (part @ NORMALS.T).max(1)).max(1) for part in skin[:4]], 1)


def update(a, bank, clip, t, tr, im, side, surfaces, px):
    from arm_twist import matrix
    from cast_export import game_keys
    from civilian_clearance import Regions
    from hand_intersections import HandSurfaces
    from john_restore_playback import sample
    from stock_playback import world_matrices

    keys = [(side + n, "rotation") for n in ("Arm", "ForeArm", "Hand")]
    if not all(k in tr for k in keys):
        return
    if any((n, "translation") in tr or (n, "scale") in tr for n, _ in keys):
        return
    nodes = [a.nodes[a.names[k[0]]] for k in keys]
    rest = matrix(np.array([n.rotation for n in nodes]))
    src = matrix(np.stack([tr[k] for k in keys], axis=1))
    peak = bend(src, rest)[:, 2].max()
    if peak < np.radians(114):
        return
    contact = setup(a, bank, side, clip["name"], px)
    if contact is None:
        return
    if side not in surfaces:
        surfaces[side] = ArmEdges(a, side, limit=1536)
    edges = surfaces[side]
    if not len(edges.edges):
        return
    world = world_matrices(a, tr)
    w = world[0]
    scales = [np.linalg.norm(w[a.names[k[0]], :3, 0]) * px for k in keys[:-1]]
    seg = np.array([node.translation for node in nodes[1:]]) * np.array(scales)[:, None]
    args = rest, seg, contact
    skin = strain_basis(a, side, world[:-1], edges, px)
    opt = solve(src, *args, t, clip["extras"]["loop"], px, skin)
    for factor in (1.0, 0.7, 0.4):
        u = opt * factor
        candidate = refine(t, tr, im, keys, args, u)
        if candidate is None:
            continue
        refined, base, after = candidate

        def metrics(tracks):
            mid = sample(tracks, im)
            combined = {k: np.vstack([v, mid[k]]) for k, v in tracks.items()}
            w = world_matrices(a, combined)
            strain = norm(edges.edge_vectors(w).transpose(0, 2, 1))[:, :, 0] - 1
            r = matrix(np.stack([combined[k] for k in keys], axis=1))
            peak = bend(r, rest).max(0)
            return peak, (strain**2).mean(), w

        old, cost, wb = metrics(base)
        new, value, wa = metrics(after)
        if not accepted(old, new, cost, value):
            continue
        if "region" not in surfaces:
            surfaces["region"] = Regions(a)
        before = clearance(surfaces["region"], a, wb, side, px)
        after_gap = clearance(surfaces["region"], a, wa, side, px)
        if np.max(np.minimum(before, 0.0) - after_gap) > 1.25:
            continue
        if "hands" not in surfaces:
            surfaces["hands"] = HandSurfaces(a)
        if list(surfaces["hands"].intersections(wa, px)):
            continue
        game_keys(clip["extras"], refined)
        return refined, after


def build(path, output):
    if path.resolve() == output.resolve():
        raise ValueError("Provide separate output")
    from carryfit import subset
    from guard_restore_playback import write_tracks
    from halberd import prop_scale
    from john_restore_playback import read
    from repair_cast import save

    bank = path.stem
    a, d = subset(path, ())
    px = prop_scale(a, bank)
    data = bytearray(a.data)
    surfaces = {}
    changed = []
    for c in d["animations"]:
        t, tr, im = read(a, c)
        old = t, tr
        for side in ("Left", "Right"):
            result = update(a, bank, c, t, tr, im, side, surfaces, px)
            if result is not None:
                t, tr = result
        if tr is old[1]:
            continue
        changed.append(c["name"])
        write_tracks(a, d, data, c, *old, t, tr)
    save(output, d, data)
    return changed


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("path", type=Path)
    p.add_argument("output", type=Path)
    print(build(**vars(p.parse_args())))
