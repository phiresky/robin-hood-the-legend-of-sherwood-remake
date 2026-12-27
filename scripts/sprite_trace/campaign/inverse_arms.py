"""Fit world-space equipment assemblies to sixteen simultaneous silhouettes.

Call after the humanoid pose hook. Each assembly is rigid, including its
strings and ammunition. Optimize the correction trajectory about hand
contacts while keeping the fitted body fixed in the visibility calculation.
"""

from dataclasses import dataclass

import numpy as np
from batches import height
from pixel_arms import _exposed
from pixel_pose import _surface, _world
from reconstruct_pair import PREFIXES
from scipy.optimize import minimize
from scipy.spatial.transform import Rotation
from sequence_fit import masks, silhouette_loss, smooth

RIGID = (
    "Staff",
    "Pole",
    "Sword",
    "Shield",
    "Axe",
    "Mace",
    "Hatchet",
    "Club",
    "Bow",
    "Crossbow",
)


@dataclass
class _Assembly:
    """One rigid body's projected samples and palm constraints over the clip."""

    parts: list[str]
    section: slice
    pivot: np.ndarray
    arm: np.ndarray
    grip: np.ndarray
    held: np.ndarray
    gap: np.ndarray
    strength: np.ndarray
    limit: np.ndarray


def _parts(name, tracks):
    yield name
    if name in ("Bow", "Crossbow"):
        for p, kind in tracks:
            if kind == "scale" and (
                "string" in p.lower() or p in ("Arrow", "Crossbow bolt")
            ):
                yield p


def _grips(name, tracks, px, palms, local):
    """Return contact points on the grip, keeping both hands on long hafts."""
    n = len(palms)
    origin = tracks[name, "translation"][:n] * px
    axis = 2 if name == "Crossbow" else 1
    direction = Rotation.from_quat(tracks[name, "rotation"][:n]).as_matrix()[:, :, axis]
    limit = {"Staff": 0.44, "Pole": 0.44, "Crossbow": 0.23, "Shield": 0.17}.get(
        name, 0.085
    )
    bounds = np.array([local[:, axis].min(), local[:, axis].max()])
    reach = np.ptp(bounds) * limit
    lo, hi = np.clip(bounds, -reach, reach)
    unit = px * tracks[name, "scale"][:n, axis, None]
    along = np.sum((palms - origin[:, None]) * direction[:, None], axis=2)
    contact = (
        origin[:, None]
        + np.clip(along, unit * lo, unit * hi)[:, :, None] * direction[:, None]
    )
    gap = np.linalg.norm(contact - palms, axis=2)
    held = gap < 4.0
    pivot = np.sum((contact - origin[:, None]) * held[:, :, None], axis=1)
    pivot = origin + pivot / np.maximum(held.sum(1, keepdims=True), 1)
    return pivot, contact, held


def _rotation(step):
    # Cayley coordinates. Scale the three angular variables to approximate
    # displacement in pixels at an 18-pixel lever arm.
    a = step[:, 3:] / 36
    return Rotation.from_quat(np.column_stack((a, np.ones(len(a)))))


def _solve(base, weights, images, groups, loop):
    n = len(base)
    shape = n, len(groups), 6

    def objective(raw):
        x = raw.reshape(shape)
        trial = base.copy()
        for i, assembly in enumerate(groups):
            rot = _rotation(x[:, i]).as_matrix()
            trial[:, assembly.section] = (
                assembly.arm @ rot.transpose(0, 2, 1)
                + (assembly.pivot + x[:, i, :3])[:, None]
            )

        value, g = silhouette_loss(trial, weights, images)
        temporal, grad = smooth(x, loop)
        value += 1.65 * temporal
        grad *= 1.65
        for i, assembly in enumerate(groups):
            step = x[:, i]
            delta = step[:, None, :3]
            rot = _rotation(step).as_matrix()
            handle = assembly.grip @ rot.transpose(0, 2, 1)
            residual = handle - assembly.grip + delta + assembly.gap
            # Retain a dead zone for imperfect palm landmarks. The hand
            # surface can still touch the handle at a subpixel distance.
            length = np.linalg.norm(residual, axis=2, keepdims=True)
            extra = np.maximum(0, length - 0.85) * assembly.held[:, :, None]
            value += 5 * np.sum(extra**2)
            pull = 10 * extra * residual / np.maximum(length, 1e-8)
            force = g[:, assembly.section]
            grad[:, i, :3] += force.sum(1) + pull.sum(1)
            radial = trial[:, assembly.section] - assembly.pivot[:, None] - delta
            torque = np.cross(radial, force).sum(1) + np.cross(handle, pull).sum(1)
            a = step[:, 3:] / 36
            grad[:, i, 3:] += (torque + np.cross(torque, a)) / (
                18 * (1 + np.sum(a * a, axis=1, keepdims=True))
            )
            value += 0.5 * np.sum(step * step * assembly.strength)
            grad[:, i] += assembly.strength * step
        return value, grad.ravel()

    limit = np.stack([group.limit for group in groups], axis=1).ravel()
    result = minimize(
        objective,
        np.zeros(limit.size),
        method="L-BFGS-B",
        jac=True,
        bounds=np.stack((-limit, limit), axis=1),
        options={"maxiter": 9, "ftol": 1e-7},
    )
    if not np.isfinite(result.fun):
        raise ValueError("Non-finite equipment fit")
    return result.x.reshape(shape)


def hook(bank, clip, actor, tr, original):
    if (
        bank.startswith("Knight")
        or clip.name in PREFIXES
        or clip.name == "WaitingHidden"
    ):
        return
    n = len(clip.extras["frames"])
    names = [
        name for name in RIGID if (name, "scale") in tr and tr[name, "scale"][:n].any()
    ]
    if not names:
        return
    px = height(bank) / np.ptp(actor.v[:, 1])
    world = _world(actor, tr, n)
    lut, props = _surface(actor)
    skin = (world[:, actor.ids] @ actor.inv)[:, :, :3].astype("f") * px
    body = (skin.transpose(0, 2, 1, 3).reshape(n, 3, -1) @ lut).transpose(0, 2, 1)
    wrists, fore = [
        world[:, [actor.names[s + joint] for s in ("Left", "Right")]][:, :, :3, 3] * px
        for joint in ("Hand", "ForeArm")
    ]
    palms = wrists + 1.8 * (wrists - fore) / np.maximum(
        np.linalg.norm(wrists - fore, axis=2, keepdims=True), 1e-8
    )
    clouds = [body]
    weights = [np.full(body.shape[1], 0.68, "f")]
    groups = []
    for name in names:
        active = np.array([_exposed(tr, name, k) for k in range(n)])
        if not clip.extras["loop"] and clip.name.startswith("Transition"):
            active[[0, -1]] = False
        if not active.any():
            continue
        pivot, handles, held = _grips(name, tr, px, palms, props[name])
        start = sum(p.shape[1] for p in clouds)
        parts = list(_parts(name, tr))
        for p in parts:
            scale = tr[p, "scale"][:n]
            rot = Rotation.from_quat(tr[p, "rotation"][:n]).as_matrix()
            points = (
                props[p] * scale[:, None] @ rot.transpose(0, 2, 1)
                + tr[p, "translation"][:n, None]
            )
            clouds.append(np.where(scale.all(1)[:, None, None], points * px, 1e4))
            density = {"Shield": 2.8, "Crossbow": 1.1, "Staff": 1.3, "Pole": 1.3}.get(
                p, 0.86 if p == name else 0.11
            )
            weights.append(np.full(points.shape[1], density, "f"))
        section = slice(start, sum(p.shape[1] for p in clouds))
        arm = np.concatenate(clouds[-len(parts) :], axis=1) - pivot[:, None]
        held_any = held.any(1)
        strength = np.where(held_any, 1.0, 3.2)[:, None] * np.array(
            [4.5] * 3 + [1.35] * 3
        )
        limit = (active * np.where(held_any, 1.0, 0.45))[:, None] * np.array(
            [0.85] * 3 + [2.4] * 3
        )
        groups.append(
            _Assembly(
                parts,
                section,
                pivot,
                arm,
                handles - pivot[:, None],
                held,
                handles - palms,
                strength,
                limit,
            )
        )

    if not groups:
        return
    steps = _solve(
        np.concatenate(clouds, axis=1),
        np.concatenate(weights),
        masks(bank, clip),
        groups,
        clip.extras["loop"],
    )
    for i, assembly in enumerate(groups):
        grip, held, gap = assembly.grip, assembly.held, assembly.gap
        pivot = assembly.pivot
        step = steps[:, i]
        # Bound the worst new gap over the complete trajectory. Back off
        # uniformly so the final clip cannot acquire an isolated flick.
        for factor in (1, 0.5, 0.25, 0.125):
            motion = step * factor
            rot = _rotation(motion)
            shift = (
                grip @ rot.as_matrix().transpose(0, 2, 1) - grip + motion[:, None, :3]
            )
            if np.all(
                np.linalg.norm(gap + shift, axis=2)[held]
                <= np.maximum(1.35, np.linalg.norm(gap, axis=2)[held] + 0.28)
            ):
                break
        else:
            continue
        for part in assembly.parts:
            keys = np.flatnonzero(tr[part, "scale"][:n].all(1) & motion.any(1))
            if not len(keys):
                continue
            t, q = tr[part, "translation"], tr[part, "rotation"]
            t[keys] = (
                rot[keys].apply(t[keys] * px - pivot[keys])
                + pivot[keys]
                + motion[keys, :3]
            ) / px
            q[keys] = (rot[keys] * Rotation.from_quat(q[keys])).as_quat()
