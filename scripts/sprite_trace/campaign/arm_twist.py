"""Redistribute upper and lower arm roll without moving the fingers or weapons."""

import argparse
from pathlib import Path

import numpy as np
from scipy.optimize import minimize
from scipy.spatial.transform import Rotation

from arm_twist_skin import ArmEdges, strain
from carryfit import subset
from cast_export import game_keys
from guard_restore_ik import skew, unit
from guard_restore_playback import insert, midpoint, write_tracks
from john_restore_playback import roll
from repair_cast import save
from stock_playback import world_matrices

SIDES = ("Left", "Right")
BONES = ("Arm", "ForeArm", "Hand")


def matrix(q):
    return Rotation.from_quat(q.reshape(-1, 4)).as_matrix().reshape(*q.shape[:-1], 3, 3)


def quat(r):
    return Rotation.from_matrix(r.reshape(-1, 3, 3)).as_quat().reshape(*r.shape[:-2], 4)


def angle_cost(r, rest):
    # 1 - cos of relative angle. This ignores arbitrary quaternion signs.
    return 0.25 * np.sum((r - rest) ** 2, axis=(-2, -1))


def objective(theta, src, axes, rest, temporal, loop, edges=None, branch=None):
    theta = theta.reshape(-1, 2)
    r = roll(src, axes, theta)
    threshold = np.array([1.37, 1.16, 0.46])
    scale = np.array([1.0, 1.4, 1.8])
    gap = angle_cost(r, rest)
    excess = np.maximum(gap - threshold, 0)
    value = np.sum(scale * (excess**2 + 0.03 * gap)) + 0.045 * np.sum(theta**2)
    grad = scale[:, None, None] * (excess + 0.015)[:, :, None, None] * (r - rest)
    # The derivative of the cosine penalty vanishes near a half turn.
    # Above 120 degrees use the scalar quaternion component too, with
    # a small smooth region where the two directions of roll coincide.
    scalar = np.sqrt(np.maximum(1.0 - 0.5 * gap, 0.0) + 1.0e-5)
    severe = np.maximum(0.5 - scalar, 0.0)
    value += 2.4 * np.sum(severe**2)
    grad += (0.6 * severe / scalar)[:, :, None, None] * (r - rest)
    gt = 0.09 * theta
    # Smooth corrections on a continuous branch, and penalize sudden changes
    # to the local rotations themselves. Do not mix independent clips.
    i = np.arange(len(src) if loop else len(src) - 1)
    j = (i + 1) % len(src)
    delta = theta[i] - theta[j]
    diff = r[i] - r[j]
    step = 0.25 * np.sum(diff**2, axis=(2, 3))
    amount = temporal[:, None]
    value += np.sum(amount * (0.35 * delta**2)) + np.sum(
        amount * (0.12 * step + 0.8 * step**2)
    )
    velocity = (amount * (0.06 + 0.8 * step))[:, :, None, None] * diff
    grad[i] += velocity
    grad[j] -= velocity
    gt[i] += 0.7 * amount * delta
    gt[j] -= 0.7 * amount * delta
    # The derivative of a rotation about axis a is [a]x R. Undo each
    # increment in the child's frame, preserving the distal world pose.
    x, y = skew(axes)
    up, fore, hand = r.transpose(1, 0, 2, 3)
    gu, gf, gh = grad.transpose(1, 0, 2, 3)
    gt[:, 0] += np.sum(gu * (up @ x) - gf * (x @ fore), axis=(1, 2))
    gt[:, 1] += np.sum(gf * (fore @ y) - gh * (y @ hand), axis=(1, 2))
    if edges is not None:
        cost, gradient = strain(theta, edges)
        value += 18 * cost.sum()
        gt += 18 * gradient
    if branch is not None:
        cost, gradient = branch_cost(theta, branch)
        value += cost
        gt += gradient
    return value, gt.ravel()


def lift(source, axes, rest, joint):
    """Continuous signed quaternion projections on a local bind pose.

    Roll is right multiplication at the parent and inverse left
    multiplication at its child. Each projection is bilinear in the
    two half-angle sine/cosine pairs. Unwrap the source only once.
    """
    q = quat(source[:, joint])
    flips = np.sum(q[1:] * q[:-1], axis=1) < 0
    q[1:] *= np.cumprod(np.where(flips, -1.0, 1.0))[:, None]
    R = Rotation.from_quat(q)
    I = Rotation.identity()
    U, V = (Rotation.from_quat(np.r_[a, 0.0]) for a in axes)
    coefficients = np.zeros((len(q), 2, 2))
    basis = quat(rest[joint])
    for i, up in enumerate([I, U]):
        for j, fore in enumerate([I, V]):
            if joint == 0 and j or joint == 2 and i:
                continue
            product = (R * up, up.inv() * R * fore, fore.inv() * R)[joint]
            coefficients[:, i, j] = product.as_quat() @ basis
    if coefficients[:, 0, 0].sum() < 0:
        coefficients *= -1
    return joint, coefficients


def branch_cost(theta, branch):
    """Keep the corrected path on one side of a half turn."""
    joint, coefficients = branch
    c, s = np.cos(theta * 0.5), np.sin(theta * 0.5)
    x, y = np.stack([c, s], axis=-1).transpose(1, 0, 2)
    dx, dy = np.stack([-s, c], axis=-1).transpose(1, 0, 2) * 0.5
    if joint == 0:
        y[:] = [1, 0]
        dy[:] = 0
    elif joint == 2:
        x[:] = [1, 0]
        dx[:] = 0

    def product(a, b):
        return np.einsum("ni,nij,nj->n", a, coefficients, b)

    delta = np.minimum(product(x, y) - 0.25, 0)
    return 32.0 * np.sum(delta**2), 64.0 * delta[:, None] * np.column_stack(
        [product(dx, y), product(x, dy)]
    )


def solve(source, axes, rest, times, loop, edges, upper_only=False):
    n = len(source) - 1
    src = source[:n]
    dt = np.diff(times)[: n if loop else n - 1]
    temporal = np.clip(0.05 / dt, 0.3, 12.0)
    args = (src, axes, rest, temporal, loop, edges)
    base = np.zeros((n, 2))
    # A perfectly flipped joint is stationary under the cosine loss.
    # A coarse search on the circle provides a second starting direction.
    scores = []
    candidates = []
    for angle in (
        (0.0, 0.0),
        (0.85, 0.0),
        (-0.85, 0.0),
        (0.0, 0.85),
        (0.0, -0.85),
        (0.65, -0.65),
        (-0.65, 0.65),
        (0.65, 0.65),
        (-0.65, -0.65),
    ):
        angles = np.broadcast_to(angle, base.shape)
        gap = angle_cost(roll(src, axes, angles), rest)
        scores.append(
            (np.maximum(gap - [1.37, 1.16, 0.46], 0) ** 2 * [1.0, 1.4, 1.8]).sum(1)
            + 0.045 * np.sum(angles**2, axis=1)
        )
        candidates.append(angle)
    seed = np.array(candidates)[np.argmin(np.stack(scores), axis=0)]
    opt = minimize(
        objective,
        seed.ravel(),
        args=args,
        method="L-BFGS-B",
        jac=True,
        bounds=[(-1.75, 1.75), (0.0, 0.0) if upper_only else (-1.75, 1.75)] * n,
        options={"maxiter": 55, "ftol": 1.0e-8},
    )
    if not np.isfinite(opt.fun):
        raise ValueError("Nonfinite roll fit")
    initial = objective(base, *args)[0]
    budget = strain(base, edges)[0].mean()
    best = None

    def assess(candidate):
        for factor in (1.0, 0.65, 0.35, 0.15):
            theta = factor * candidate
            full = np.vstack([theta, theta[0 if loop else -1]])
            fitted = roll(source, axes, full)
            if worsens(source, fitted, rest) or unsafe_peak(source, fitted, rest):
                continue
            energy = strain(theta, edges)[0].mean()
            if energy > budget * 1.015:
                continue
            value = objective(theta, *args)[0]
            if value < initial:
                return full, energy, value
        return None

    best = assess(opt.x.reshape(-1, 2))
    fitted = source if best is None else roll(source, axes, best[0])
    peak = angle_cost(fitted, rest).max(0)
    # A sign-independent fit can settle on opposite sides of a half
    # turn in adjacent poses. Try a continuous lift for the worst joint.
    if peak.max() > 1.94:
        index = int(peak.argmax())
        branch = lift(src, axes, rest, index)
        if branch[1][:, 0, 0].min() > -0.72:
            alt = minimize(
                objective,
                base.ravel(),
                args=(*args, branch),
                method="L-BFGS-B",
                jac=True,
                bounds=[(-1.75, 1.75), (0.0, 0.0) if upper_only else (-1.75, 1.75)] * n,
                options={"maxiter": 45, "ftol": 1.0e-8},
            )
            other = assess(alt.x.reshape(-1, 2))
            if other is not None:
                after = angle_cost(roll(source, axes, other[0]), rest).max(0)
                if best is None or (
                    after[index] < peak[index] - 0.015
                    and other[1] <= min(budget, 1.03 * best[1])
                ):
                    best = other
    return None if best is None else best[0]


def unsafe_peak(before, after, rest):
    # Check both arms. Inserting a synchronized key for the left arm
    # also samples the right arm, including any previously hidden extremes.
    def peak(r):
        return np.arccos(np.clip(1.0 - angle_cost(r, rest).max(0), -1, 1))

    return np.any(
        peak(after)
        > np.maximum(np.radians([155, 149, 91]), peak(before) + np.radians(1.0))
    )


def worsens(src, new, rest):
    # Reject a solution that reduces average strain by creating a new
    # severe bend elsewhere. Include the short arcs between samples.
    def peak(r):
        middle = matrix(halfway(quat(r)))
        return np.arccos(
            np.clip(1 - angle_cost(np.concatenate([r, middle]), rest).max(0), -1, 1)
        )

    return np.any(
        peak(new) > np.maximum(np.radians([155, 149, 91]), peak(src) + np.radians(0.4))
    )


def joints(q, axes):
    r = matrix(q)
    arm = r[:, 0]
    fore = arm @ r[:, 1]
    return np.stack((arm @ axes[0], fore @ axes[1]), axis=1), fore @ r[:, 2]


def halfway(q):
    a, b = q[:-1], q[1:]
    return unit(a + np.where((a * b).sum(-1, keepdims=True) < 0, -1.0, 1.0) * b)


def refine(times, tr, inter, changes):
    """Match the original interpolation at each newly introduced time."""
    for _ in range(10):
        add = np.zeros(len(times) - 1, bool)
        result = tr.copy()
        for keys, (axes, theta) in changes.items():
            source = np.stack([tr[k] for k in keys], axis=1)
            corrected = quat(roll(matrix(source), axes, theta))
            for k, q in zip(keys, corrected.transpose(1, 0, 2), strict=True):
                if k == keys[2] and not theta[:, 1].any():
                    continue
                result[k] = q.astype("<f4")
            # Constant offsets cancel exactly in parent-child interpolation.
            p, r = joints(halfway(source), axes)
            u, v = joints(halfway(corrected), axes)
            add |= (np.linalg.norm(p - u, axis=2).max(1) > 0.0014) | (
                angle_cost(r, v) > 5.0e-6
            )
        if not add.any():
            return times, result
        times = insert(times, (times[1:] + times[:-1]) * 0.5, add)
        tr = {
            k: insert(v, midpoint(v, k[1] == "rotation", inter[k]), add)
            for k, v in tr.items()
        }
        changes = {
            keys: (axes, insert(theta, (theta[1:] + theta[:-1]) * 0.5, add))
            for keys, (axes, theta) in changes.items()
        }
    raise ValueError("Midpoint refinement did not converge")


def update(m, doc, clip, data, surfaces):
    refs = {
        (m.nodes[c["target"]["node"]].name, c["target"]["path"]): clip["samplers"][
            c["sampler"]
        ]
        for c in clip["channels"]
    }
    times = m.get(clip["samplers"][0]["input"]).ravel()
    changes = {}
    controls = {}
    world = None
    for side in SIDES:
        keys = tuple((side + name, "rotation") for name in BONES)
        nodes = [m.nodes[m.names[k[0]]] for k in keys]
        if any((k[0], "translation") in refs for k in keys):
            continue
        source = np.stack([m.get(refs[k]["output"]) for k in keys], axis=1)
        rest = np.array([node.rotation for node in nodes])
        controls[keys] = (matrix(source), matrix(rest))
        worst = np.min(np.abs(np.sum(source * rest, axis=2)), axis=0)
        if np.all(worst > np.cos(np.deg2rad([150, 127, 99]) * 0.5)):
            continue
        axes = unit(np.array([n.translation for n in nodes[1:]]))
        if side not in surfaces:
            surfaces[side] = ArmEdges(m, side)
        if not len(surfaces[side].edges):
            continue
        if world is None:
            world = world_matrices(m, {k: m.get(s["output"]) for k, s in refs.items()})
        edges = surfaces[side].basis(world[:-1], axes)
        # A second wrist branch (such as a segmented cuff leading to
        # a separate grip) must keep its entire forearm transform.
        upper_only = len(nodes[1].children) > 1
        theta = solve(
            matrix(source),
            axes,
            matrix(rest),
            times,
            clip["extras"]["loop"],
            edges,
            upper_only,
        )
        if theta is not None:
            changes[keys] = axes, theta
    if not changes:
        return 0
    tr = {k: m.get(s["output"]) for k, s in refs.items()}
    inter = {k: s.get("interpolation", "LINEAR") for k, s in refs.items()}
    # Keep a safe individual result if fitting both arms would expose
    # a severe peak. Prefer the larger relief when only one can be kept.
    trials = [changes]
    if len(changes) > 1:
        trials.extend({k: v} for k, v in changes.items())
    best = None
    for attempt in trials:
        refined, fitted = refine(times, tr, inter, attempt)
        for keys, (before, rest) in controls.items():
            after = matrix(np.stack([fitted[k] for k in keys], axis=1))
            if unsafe_peak(before, after, rest):
                break
        else:
            game_keys(clip["extras"], refined)
            relief = sum(
                np.sum(
                    angle_cost(controls[k][0], controls[k][1])
                    - angle_cost(roll(controls[k][0], axes, theta), controls[k][1])
                )
                for k, (axes, theta) in attempt.items()
            )
            if best is None or relief > best[0]:
                best = (relief, refined, fitted)
            if attempt is changes:
                break
    if best is None:
        return 0
    return write_tracks(m, doc, data, clip, times, tr, *best[1:])


def build(path, output):
    if path.resolve() == output.resolve():
        raise ValueError("Use separate output")
    m, doc = subset(path, ())
    surfaces = {}
    data = bytearray(m.data)
    total = 0
    for clip in doc["animations"]:
        try:
            total += update(m, doc, clip, data, surfaces)
        except ValueError as ex:
            raise ValueError(clip["name"]) from ex
    save(output, doc, data)
    return total


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("output", type=Path)
    print(build(**vars(parser.parse_args())))
