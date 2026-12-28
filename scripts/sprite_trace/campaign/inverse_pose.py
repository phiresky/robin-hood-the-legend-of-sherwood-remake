"""Fit humanoid clips jointly in screen space with ground-space foot constraints.

Call hook from repair_cast.refit before the weapon pass. The support calculation
uses the entering sprite's travel distance. Repeated ticks hold the pose and
do not cause additional displacement.
"""

import numpy as np
from scipy.optimize import minimize
from scipy.spatial.transform import Rotation
from scripts.sprite_trace.campaign.temporal_audit import travel

from batches import height, reference_height
from pixel_pose import (
    BONES,
    COUNT,
    MARKERS,
    SIDES,
    _attachments,
    _linearize,
    _surface,
    _world,
)
from repair_cast import tracks_for
from sequence_fit import masks, silhouette_loss

JOINTS = (
    BONES
    + ("Spine01", "neck")
    + tuple(side + joint for side in SIDES for joint in ("Shoulder", "Foot"))
)


def _floor(actor, px):
    """Estimate left and right toe heights independently from the idle stance."""
    if not hasattr(actor, "_stance_height"):
        actor._stance_height = None
        for clip in actor.a.animations:
            if clip.name == "WaitingUpright":
                m = _world(actor, tracks_for(actor, clip), len(clip.extras["frames"]))
                feet = [actor.names[name] for name in MARKERS[4:6]]
                actor._stance_height = np.median(m[:, feet, 1, 3], axis=0) * px
                break
    return actor._stance_height


def _support(clip, toes, floor):
    """Recognize planted segments and estimate their residual horizontal slip."""
    n = len(toes)
    frames = np.asarray(clip.extras["frames"])
    axis = travel(clip.name)
    reference = np.zeros_like(toes)
    if floor is None:
        grounded = toes[:, :, 1] < toes[:, :, 1].min(axis=0) + 1.25
    else:
        grounded = np.abs(toes[:, :, 1] - floor) <= 1.25
    support = grounded & np.roll(grounded, -1, axis=0)
    if not clip.extras["loop"]:
        support[-1] = False
    if n > 1 and (axis or not frames[:, 1].any()):
        delta = np.roll(toes, -1, axis=0) - toes
        delta[:, :, [0, 2]] += np.roll(frames[:, 1], -1)[:, None, None] * np.array(
            axis or (0, 0)
        )
        # Ground clearance may change deliberately during push-off. Preserve
        # vertical motion and avoid dragging a low but swinging foot backward.
        delta[:, :, 1] = 0
        speed = np.linalg.norm(delta, axis=2)
        support &= speed < 2.5
        reference = delta / np.maximum(1, speed[:, :, None] / 1.5)
    else:
        support[:] = False
    return grounded, support, reference


def _differences(clip):
    """Finite differences on nonuniform keys, with one seam for a loop."""
    duration = np.asarray(clip.extras["frames"])[:, 0] + 1
    eye = np.eye(len(duration))
    scale = np.sqrt(np.median(duration) / duration).clip(0.5, 1.6)
    first = (np.roll(eye, -1, axis=0) - eye) * scale[:, None]
    if not clip.extras["loop"]:
        first[-1] = 0
    second = first @ first
    if not clip.extras["loop"]:
        second[-2:] = 0
    return first.T @ first + 0.6 * second.T @ second


def _solve(
    base,
    jac,
    contact,
    holds,
    dual,
    stance,
    images,
    clip,
    loss=silhouette_loss,
    *,
    lock_root=False,
    lock_ends=False,
    short_transition=False,
    mobile=False,
    toe_weight=None,
):
    n, p = jac.shape[:2]
    grounded, support, reference = stance
    precision = np.full((n, 6), 8.0)
    precision[:, :2] += holds * 48
    precision[:, 2:4] += grounded * (9 if mobile else 40)
    precision[:, 4:6] += grounded * (18 if mobile else 60)
    if "Climbing" in clip.name:
        precision[:, :2] += 120
    marker = contact[:, :, :6]
    relative = (marker[:, :, 0] - marker[:, :, 1]) * dual[:, None, None]
    c = (marker * np.sqrt(precision[:, None, :, None])).reshape(n, p, -1)
    # Whiten each key's independent regularizer for L-BFGS. Evaluate the
    # temporal penalty on actual joint and marker offsets, since whitened
    # coordinates change whenever a foot lands or a hand grabs a weapon.
    weight = 3 if mobile else 6
    prior = np.array([weight / 0.08**2] * (p - 3) + [weight / 0.75**2] * 3)
    gram = c @ c.transpose(0, 2, 1) + 150 * (relative @ relative.transpose(0, 2, 1))
    # Keep authored toe clearance even in the swing phase. A few tenths of a
    # pixel of vertical movement can put a swinging foot back on the ground.
    toe_height = marker[:, :, 4:, 1]
    if toe_weight is None:
        toe_weight = 36 if mobile else 14000
    clearance = toe_height @ toe_height.transpose(0, 2, 1)
    for factor in np.atleast_1d(toe_weight):
        gram += float(factor) * clearance
    inverse = np.linalg.inv(np.linalg.cholesky(gram + np.diag(prior)))
    if lock_root:
        inverse[:, :, -3:] = 0
    if lock_ends:
        inverse[[0, -1]] = 0
    elif mobile and clip.name.startswith("Transition"):
        # The caller validates both adjacent clips after reassembling the bank.
        # Let both endpoints move even when there are no intermediate keys.
        pass
    elif short_transition:
        # A two-key transition has no interior keys. Penalize both ends
        # and limit wrist displacement before updating the attached props.
        inverse *= 0.25
    elif travel(clip.name) and n >= 6:
        # Keep the cycle join fixed where transitions enter and leave it.
        inverse[[0, -1]] = 0
    elif not clip.extras["loop"]:
        if clip.name.startswith("Transition"):
            inverse[[0, -1]] = 0
        elif n > 2:
            inverse[[0, -1]] *= 0.4
    mat = jac.reshape(n, p, -1)
    weights = np.full(base.shape[1], 0.26, "f")
    weights[:COUNT] = 0.68
    markers = marker.reshape(n, p, -1)
    smooth = _differences(clip)

    def objective(raw):
        v = raw.reshape(n, p)
        step = v[:, None, :] @ inverse
        shifted = base + (step.astype("f") @ mat).reshape(base.shape)
        energy, g = loss(shifted, weights, images)
        grad = (mat @ g.reshape(n, -1, 1))[:, :, 0].astype(float)
        drift = (step @ markers).reshape(n, -1)
        change = (smooth @ step[:, 0]) * prior
        motion = 12 * (smooth @ drift)
        energy += 0.5 * (
            np.sum(v * v) + np.sum(step[:, 0] * change) + np.sum(drift * motion)
        )

        toes = drift[:, 12:].reshape(n, 2, 3)
        slip = (np.roll(toes, -1, axis=0) - toes + reference) * support[:, :, None]
        energy += 85 * np.sum(slip**2)
        motion[:, 12:] += 170 * (np.roll(slip, 1, axis=0) - slip).reshape(n, -1)
        grad += change + (markers @ motion[:, :, None])[:, :, 0]
        return energy, ((inverse @ grad[:, :, None])[:, :, 0] + v).ravel()

    result = minimize(
        objective,
        np.zeros(n * p),
        method="L-BFGS-B",
        jac=True,
        options={"maxiter": 13, "ftol": 1e-6},
    )
    if not np.isfinite(result.fun):
        raise ValueError(f"{clip.name}: invalid sequence fit")
    return (result.x.reshape(n, 1, p) @ inverse).reshape(n, -1, 3)


def hook(
    bank,
    clip,
    actor,
    tr,
    original,
    *,
    loss=silhouette_loss,
    upper_only=False,
    lock_ends=False,
    short_transition=False,
    mobile=False,
    toe_weight=None,
    restrict=None,
):
    """Update existing local tracks with one common trust radius per clip."""
    n = len(clip.extras["frames"])
    short_transition = (
        (short_transition or mobile) and clip.name.startswith("Transition") and n == 2
    )
    upper_only = upper_only or (short_transition and not mobile)
    if (
        bank.startswith("Knight")
        or ("Hips", "translation") not in tr
        or not all(k in actor.names for k in MARKERS)
        or (clip.name.startswith("Transition") and n <= 2 and not short_transition)
        or clip.name == "WaitingHidden"
    ):
        return
    px = height(bank) / reference_height(actor.a.asset.extras, np.ptp(actor.v[:, 1]))
    names = [name for name in JOINTS if (name, "rotation") in tr]
    if upper_only:
        names = [
            name
            for name in names
            if name != "Hips" and not name.endswith(("Leg", "Foot"))
        ]
    lut, props = _surface(actor)
    world = _world(actor, tr, n)
    base, jac, pos, contact = _linearize(actor, world, names, px, lut)
    clouds, anchors, holds, dual, visible = _attachments(
        actor, world, tr, props, px, pos
    )
    if clouds:
        more = []
        for name, points in clouds.items():
            anchor = contact[np.arange(n), :, anchors[name], :]
            more.append(
                np.broadcast_to(
                    anchor[:, :, None, :], (n, jac.shape[1], points.shape[1], 3)
                )
            )
        jac = np.concatenate([jac, *more], axis=2)
        base = np.concatenate([base, *clouds.values()], axis=1)
    stance = _support(clip, pos[:, 4:6], _floor(actor, px))
    step = _solve(
        base,
        jac,
        contact,
        holds,
        dual,
        stance,
        masks(bank, clip),
        clip,
        loss,
        lock_root=upper_only,
        lock_ends=lock_ends,
        short_transition=short_transition,
        mobile=mobile,
        toe_weight=toe_weight,
    )
    if restrict is not None:
        restrict(clip.name, names, step)
    norm = np.linalg.norm(step, axis=2)
    drift = (step.reshape(n, 1, -1) @ contact.reshape(n, contact.shape[1], -1)).reshape(
        n, -1, 3
    )
    distance = np.linalg.norm(drift, axis=2)
    grip = np.linalg.norm(drift[:, 0] - drift[:, 1], axis=1)[dual].max(initial=0)
    step /= max(
        1.0,
        distance[:, :2][holds].max(initial=0) / 0.9,
        grip / 0.38,
        distance[:, :2].max() / (1.5 if mobile else 0.45) if short_transition else 0,
        distance[:, 4:6][stance[0]].max(initial=0) / 0.8,
        norm[:, :-1].max(initial=0) / 0.14,
        norm[:, -1].max() / 1.5,
    )
    parent = {c: i for i, node in enumerate(actor.nodes) for c in node.children}
    for j, name in enumerate(names):
        axis = world[:, parent[actor.names[name]], :3, :3]
        rot = (
            np.linalg.solve(axis, step[:, j, :, None])[:, :, 0]
            * np.linalg.norm(axis[:, :, 0], axis=1)[:, None]
        )
        key = name, "rotation"
        tr[key][:n] = (
            Rotation.from_rotvec(rot) * Rotation.from_quat(original[key][:n])
        ).as_quat()
    root = world[:, parent[actor.names["Hips"]], :3, :3]
    translation = np.linalg.solve(root, step[:, -1, :, None] / px)[:, :, 0]
    tr["Hips", "translation"][:n] = original["Hips", "translation"][:n] + translation
    updated = _world(actor, tr, n)
    markers = [actor.names[k] for k in MARKERS]
    delta = updated[:, markers][:, :, :3, 3] - world[:, markers][:, :, :3, 3]
    for name, index in anchors.items():
        k = np.flatnonzero(visible[name])
        tr[name, "translation"][k] += delta[k, index[k]]
