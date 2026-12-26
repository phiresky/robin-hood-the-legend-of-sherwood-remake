"""Refine seated, kneeling and carried poses against the sprite silhouettes."""

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

from armfit import arm_pose
from repair_civilians import (
    ASSETS,
    JOINTS,
    PROJ,
    _fit,
    _prepare,
    _reference,
    embedded_frames,
    load,
)


def _kneel(actor, pose, k):
    """Plant the right foot in front and bring the left knee to the ground first."""
    hip = actor.names["Hips"]
    world = actor.transforms(pose)
    for side, angles in (
        ("Right", [(-22, -7, 0), (-52, -22, -9), (-74, -39, -25), (-14, 0, 0)]),
        ("Left", [(-14, -4, 0), (0, 15, 12), (4, 15, 11), (-14, 0, 0)]),
    ):
        parent = world[hip, :3, :3]
        for bone, deg in zip(("UpLeg", "Leg", "Foot"), angles[k]):
            name = side + bone
            target = (
                Rotation.from_euler("x", deg, degrees=True).as_matrix()
                @ world[actor.names[name], :3, :3]
            )
            pose[name, "rotation"] = Rotation.from_matrix(
                np.linalg.solve(parent, target)
            ).as_quat()
            parent = target
    pose["Hips", "translation"] = pose["Hips", "translation"] + np.array(
        [(0, -6, -2), (0, -18, -6), (0, -22, -6), (0, -6, 0)][k]
    )


def target(bank, action):
    if bank == "Mendicant":
        return True
    if "Special" in action:
        return "Civilian" in bank
    if action.startswith(("BeingLifted", "BeingDropped", "BeingCarried")):
        return True
    if action in (
        "StandingUp",
        "Rolling",
        "FallingInHole",
        "DyingUpright",
        "BeingDead",
        "BeingDeadFallenBack",
        "FallingBackUpright",
    ):
        return True
    return bool(bank in ("Child", "MarianneWedding") and "Ladder" in action)


def repair(bank, action, actor, tracks):
    """Start from the already fitted model, then refine only challenging clips."""
    if not target(bank, action):
        return
    if bank == "Mendicant":
        _beggar_hands(actor, action, tracks)
    clip = next(c for c in actor.a.animations if c.name == action)
    count = len(clip.extras["frames"])
    values = []
    _, parents, zoom, *_ = _prepare(actor, bank)
    basis = actor.transforms()[parents[0], :3, :3]
    for k in range(count):
        ref = _reference(bank, clip.extras["actionId"], k)
        pose = {name: track[k] for name, track in tracks.items()}
        if "Special" in action and count == 4:
            _kneel(actor, pose, k if action.startswith("TransitionWaiting") else 3 - k)
            for name, value in pose.items():
                tracks[name][k] = value
        limits = np.r_[
            [7, 7, 7],
            np.repeat([0.32, 0.19, 0.16, 0.15, 0.45, 0.4, 0.45, 0.4, 0.31, 0.31], 3),
        ]
        values.append(_fit(actor, bank, pose, ref, limits))
    delta = gaussian_filter1d(
        np.array(values),
        0.42,
        axis=0,
        mode="wrap" if clip.extras["loop"] else "nearest",
    )
    tracks["Hips", "translation"][:count] += np.linalg.solve(
        basis, delta[:, :3].T / zoom
    ).T
    for i, name in enumerate(JOINTS):
        track = tracks[name, "rotation"]
        rot = Rotation.from_rotvec(delta[:, 3 + i * 3 : 6 + i * 3])
        track[:count] = (rot * Rotation.from_quat(track[:count])).as_quat()
    for k in range(count):
        seed = {name: track[k] for name, track in tracks.items()}
        final = _contour(actor, bank, seed, clip.extras["actionId"], k)
        for name, value in final.items():
            tracks[name][k] = value


def _beggar_hands(actor, action, tracks):
    """Bring the reaching palm to the lap after receiving the purse."""
    # The loose robe obscures the hands from most angles. Seed the targets
    # relative to the hips, with a separate motion to reveal the face.
    n = len(tracks["Hips", "translation"]) - 1
    bind = actor.transforms()
    h = np.ptp(actor.skin(bind)[:, 1])
    for k in range(n):
        pose = {name: track[k] for name, track in tracks.items()}
        world = actor.transforms(pose)
        hip = world[actor.names["Hips"], :3, 3]
        head = world[actor.names["Head"], :3, 3]
        opening = 0.0
        lift = 0.0
        if action == "ReceivingPurse":
            lift = [0, 0.08, 0.23, 0.55, 0.88, 1][k]
        elif action == "WaitingWithPurse":
            lift = 1.0
        elif action == "TransitionWaitingWithPurseWaitingUpright":
            lift = 1 - k / max(n - 1, 1)
        elif action == "BeggarShowingFace":
            opening = np.sin(np.pi * k / n) ** 4
        left = hip + h * np.array([0.055, 0.185 - 0.132 * lift, 0.36 - 0.16 * lift])
        left += opening * (head + h * np.array([0.06, 0.04, 0.05]) - left)
        right = hip + h * np.array([-0.055, 0.035, 0.23])
        for side, sign, palm in (("Left", 1, left), ("Right", -1, right)):
            rotations = arm_pose(
                actor, world, bind, h, side, palm, np.array([sign * 0.6, -1, -0.4])
            )
            for (bone, kind), R in rotations.items():
                tracks[actor.nodes[bone].name, kind][k] = Rotation.from_matrix(
                    R
                ).as_quat()


def _contour(actor, bank, pose, key, k):
    """Align the extremities to visible contours without filling interior gaps."""
    ids, parents, zoom, affects, weights, bones, coords = _prepare(actor, bank)
    root = ("Hips", "translation")
    turns = [(name, "rotation") for name in JOINTS]
    original = Rotation.from_quat([pose[t] for t in turns])
    basis = actor.transforms(pose)[parents[0], :3, :3]
    samples = []
    for d, row in enumerate(embedded_frames(ASSETS, bank, key)):
        x, y = row[k][:2]
        mask = load((ASSETS, bank, key, d, k, x, y))[1]
        v, u = np.nonzero(mask)
        samples.append(np.c_[u + x + 0.5, v + y + 0.5, np.full(len(u), 512 * d)])
    # Match only foreground pixels. The camera identifier is an extra
    # dimension spaced beyond the maximum projected character size.
    obs = np.concatenate(samples)
    tree = cKDTree(obs)
    theta = np.zeros(3 + len(ids) * 3)
    limits = np.r_[
        [2.5, 2.5, 2.5],
        np.repeat([0.15, 0.095, 0.07, 0.07, 0.25, 0.25, 0.25, 0.25, 0.185, 0.185], 3),
    ]

    def apply():
        pose[root] = start + np.linalg.solve(basis, theta[:3] / zoom)
        pose.update(
            zip(
                turns,
                (Rotation.from_rotvec(theta[3:].reshape(-1, 3)) * original).as_quat(),
            )
        )

    start = pose[root].copy()
    for _ in range(3):
        M = actor.transforms(pose)
        skin = (M[actor.ids] @ actor.inv)[bones, :3]
        p = np.einsum("vijk,vi,vk->vj", skin, weights, coords) * zoom
        projected = np.empty((16, len(p), 3))
        projected[:, :, :2] = p @ PROJ.transpose(0, 2, 1)
        projected[:, :, 2] = np.arange(16)[:, None] * 512
        pr = projected.reshape(-1, 3)
        out, near = tree.query(pr)
        gap, toward = cKDTree(pr).query(obs)
        # Outside samples pull the model inward, uncovered sprite pixels
        # pull it outward. Leave subpixel residuals and sampling gaps alone.
        a, b = np.flatnonzero(out > 1.0), np.flatnonzero(gap > 1.75)
        if not len(a) and not len(b):
            break
        idx = np.r_[a, toward[b]]
        d = idx // len(p)
        sample = idx % len(p)
        residual = np.r_[out[a] - 0.8, gap[b] - 1.4]
        vec = obs[np.r_[near[a], b], :2] - pr[idx, :2]
        vec /= np.linalg.norm(vec, axis=1, keepdims=True)
        gradients = np.einsum("ij,ijk->ik", vec, PROJ[d])
        # Differentiate projected displacement with respect to the parent
        # space rotation of each influencing joint.
        lever = p[sample, None] - M[ids, :3, 3] * zoom
        torque = np.cross(lever, gradients[:, None]) * affects[sample, :, None]
        axes = M[parents, :3, :3]
        axes /= np.linalg.norm(axes, axis=1, keepdims=True)
        jac = np.einsum("ijk,jkl->ijl", torque, axes)
        J = np.column_stack((gradients, jac.reshape(len(sample), -1)))
        reg = 40 / limits**2
        step = np.linalg.solve(J.T @ J + np.diag(reg), J.T @ residual - reg * theta)
        theta = np.clip(theta + 0.70 * step, -limits, limits)
        apply()
    return pose
