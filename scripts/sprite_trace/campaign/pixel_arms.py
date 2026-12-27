"""Refine rigid equipment against simultaneous orthographic sprite views."""

import numpy as np
from batches import height
from repair_guards import P
from scipy.ndimage import distance_transform_cdt, uniform_filter
from scipy.spatial.transform import Rotation
from sequence_fit import masks

_PROPS = ("Sword", "Staff", "Pole", "Shield")
_VIEW = P.reshape(32, 3).T
_SHIFT = np.vstack((np.eye(3), -np.eye(3)))
_ANGLE = np.arange(8) * np.pi / 4
_TILT = np.column_stack((np.cos(_ANGLE), np.zeros(8), np.sin(_ANGLE)))


def _maps(images):
    """Reward exposed shafts. Score broad shields against solid mass."""
    line = np.full(images.shape, -2.5, "f")
    solid = line.copy()
    for d, image in enumerate(images):
        y = np.flatnonzero(image.any(1))
        x = np.flatnonzero(image.any(0))
        crop = np.s_[max(0, y[0] - 8) : y[-1] + 9, max(0, x[0] - 8) : x[-1] + 9]
        mask = image[crop]
        thin = 1 - uniform_filter(mask, 9, mode="constant")
        gap = np.minimum(distance_transform_cdt(mask == 0), 7).astype("f")
        line[d][crop] = uniform_filter(
            np.where(mask, 0.16 + 1.6 * thin**2, -0.33 * gap), 3
        )
        solid[d][crop] = np.where(mask, 0.15, -0.34 * gap)
    return line, solid


def _samples(actor, name, px):
    mesh = actor.a.meshes[actor.nodes[actor.names[name]].mesh]
    v = np.concatenate([actor.get(p.attributes.POSITION) for p in mesh.primitives]) * px
    if name == "Shield":
        a = np.arange(20) * np.pi / 10
        rim = v[(v[:, :2] @ np.stack((np.cos(a), np.sin(a)))).argmax(0)]
        return rim * 0.94
    y = np.linspace(0.28, 0.99, 12) * v[:, 1].max()
    if name != "Sword":
        y = np.r_[y[::2], np.linspace(0.28, 0.99, 6) * v[:, 1].min()]
    return np.column_stack((y * 0, y, y * 0))


def _palms(actor, tr, k, px):
    world = actor.transforms({key: v[k] for key, v in tr.items()})
    result = []
    for side in ("Left", "Right"):
        hand = world[actor.names[side + "Hand"], :3, 3]
        fore = world[actor.names[side + "ForeArm"], :3, 3]
        direction = hand - fore
        result.append(
            hand * px + 1.8 * direction / max(1e-8, np.linalg.norm(direction))
        )
    return np.array(result)


def _exposed(tr, name, k):
    if not tr[name, "scale"][k].all():
        return False
    if (
        name == "Sword"
        and ("Scabbard", "scale") in tr
        and tr["Scabbard", "scale"][k].all()
    ):
        # Leave blade and scabbard coupled until the tip clears the mouth.
        out = Rotation.from_quat(tr["Scabbard", "rotation"][k]).as_matrix()[:, 1]
        axis = Rotation.from_quat(tr[name, "rotation"][k]).as_matrix()[:, 1]
        if out @ axis < -0.6:
            delta = tr[name, "translation"][k] - tr["Scabbard", "translation"][k]
            if np.linalg.norm(delta - out * (delta @ out)) < 0.12:
                return False
    return True


def _fit(tr, name, k, px, local, palms, maps):
    rot = Rotation.from_quat(tr[name, "rotation"][k]).as_matrix()
    center = tr[name, "translation"][k] * px
    samples = local * tr[name, "scale"][k]
    shield = name == "Shield"
    shaft = name in {"Staff", "Pole"}
    axis = rot[:, 1]
    about = np.zeros(3)
    if shield:
        about = rot @ np.array([0, 0.045, -0.104]) * px
    if shaft:
        along = np.clip(
            (palms - center) @ axis,
            0.86 * samples[:, 1].min(),
            0.86 * samples[:, 1].max(),
        )
        grips = along[:, None] * axis
    else:
        grips = np.tile(about, (2, 1))
    gaps = np.linalg.norm(grips + center - palms, axis=1)
    held = gaps < 4.2
    if not held.any():
        return
    anchors = grips[held]
    pivot = center + anchors.mean(0)
    # Rotate about the palm midpoint so both hands stay on the same
    # part of a pole. Angular changes never twist the blade around its axis.
    radial = anchors @ rot
    directions = _SHIFT if shield else _TILT
    steps = (6, 13) if shield else (3, 7, 13, 22)
    angles = np.vstack(([0, 0, 0], *[np.radians(d) * directions for d in steps]))
    offsets = np.zeros_like(angles)

    def evaluate(angles, offsets):
        matrices = rot @ Rotation.from_rotvec(angles).as_matrix()
        positions = pivot + offsets - matrices @ radial.mean(0)
        points = samples @ matrices.transpose(0, 2, 1) + positions[:, None]
        uv = (points.reshape(-1, 3).astype("f") @ _VIEW).reshape(-1, 16, 2)
        x, y = np.floor(uv).astype("i").T
        field = maps[int(shield)]
        size = field.shape[1]
        values = field[
            np.arange(16)[:, None],
            (y + size // 2).clip(0, size - 1),
            (x + size // 2).clip(0, size - 1),
        ]
        score = values.reshape(16, len(angles), -1).mean((0, 2))
        residual = (
            radial @ matrices.transpose(0, 2, 1) + positions[:, None] - palms[held]
        )
        gap = np.linalg.norm(residual, axis=2)
        score -= 0.025 * np.maximum(gap - 1, 0).mean(1) ** 2
        score -= 1.4 * np.sum(angles**2, axis=1) + 0.022 * np.sum(offsets**2, axis=1)
        score[(gap > np.maximum(gaps[held] + 0.35, 1.75)).any(1)] = -np.inf
        return score, positions, matrices

    score, _, _ = evaluate(angles, offsets)
    best = angles[score.argmax()]
    shifts = np.vstack(
        (_SHIFT * 1.1, np.clip((palms[held] - center - anchors).mean(0), -1, 1))
    )
    angles = np.vstack(
        (
            angles,
            best + np.radians(3 if shield else 1.6) * directions,
            np.tile(best, (len(shifts), 1)),
        )
    )
    offsets = np.vstack((np.zeros((len(angles) - len(shifts), 3)), shifts))
    score, pos, mats = evaluate(angles, offsets)
    best = score.argmax()
    if score[best] - score[0] < 0.025:
        return
    return pos[best] - center, Rotation.from_matrix(mats[best] @ rot.T).as_rotvec()


def hook(bank, clip, actor, tr, original):
    n = len(clip.extras["frames"])
    names = [p for p in _PROPS if (p, "scale") in tr and tr[p, "scale"][:n].any()]
    if not names or bank.startswith("Knight") or clip.name == "WaitingHidden":
        return
    images = masks(bank, clip)
    px = height(bank) / np.ptp(actor.v[:, 1])
    local = {p: _samples(actor, p, px) for p in names}
    delta = np.zeros((len(names), n, 2, 3))
    for k in range(n):
        visible = [i for i, p in enumerate(names) if _exposed(tr, p, k)]
        if not visible:
            continue
        maps = _maps(images[k])
        palms = _palms(actor, tr, k, px)
        for i in visible:
            p = names[i]
            change = _fit(tr, p, k, px, local[p], palms, maps)
            if change is not None:
                delta[i, k] = change
    for p, changes in zip(names, delta, strict=True):
        # Filter corrections only. Preserve fast swings and planted holds
        # while limiting isolated frame jumps and closing the loop seam.
        pad = np.pad(
            changes,
            ((1, 1), (0, 0), (0, 0)),
            mode="wrap" if clip.extras["loop"] else "edge",
        )
        smooth = 0.64 * changes + 0.18 * (pad[:-2] + pad[2:])
        for k in np.flatnonzero(changes.any((1, 2))):
            move, angle = smooth[k]
            q = tr[p, "rotation"]
            neighbors = [
                i % n for i in (k - 1, k + 1) if clip.extras["loop"] or 0 <= i < n
            ]
            for weight in (1, 0.5, 0.25):
                cand = (
                    Rotation.from_rotvec(angle * weight) * Rotation.from_quat(q[k])
                ).as_quat()
                if all(
                    abs(cand @ q[j])
                    >= np.cos(
                        min(np.pi * 5 / 12, np.arccos(min(1, abs(q[k] @ q[j]))) + 0.055)
                    )
                    for j in neighbors
                    if j != k
                ):
                    q[k] = cand
                    tr[p, "translation"][k] += move * (weight / px)
                    break
