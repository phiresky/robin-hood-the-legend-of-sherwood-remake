"""Fit Robin's drawn weapons from synchronized sprite silhouettes in all 16 views."""

import base64
import hashlib
import io
import json
from functools import lru_cache
from pathlib import Path

import numpy as np
from fidelity import embedded_frames
from PIL import Image
from scipy.ndimage import distance_transform_edt, maximum_filter
from scipy.spatial.transform import Rotation as Rot

CAST = Path(__file__).resolve().parents[3] / "output/cast"
angle = (8 - np.arange(16)) * np.pi / 8
C, S = np.cos(angle), np.sin(angle)
P = np.stack(
    [np.c_[C, C * 0, S], np.c_[-0.54464 * S, -0.83867 + 0 * C, 0.54464 * C]], 1
)


@lru_cache(maxsize=1)
def _catalog():
    return json.loads((CAST / "work/roster.json").read_bytes())


def _sprite(bank, action, pose, view):
    key = _catalog()[bank]["actions"][action]["id"]
    x, y, s = embedded_frames(CAST / "CastViewer/assets", bank, key)[view][pose]
    i = Image.open(io.BytesIO(base64.b64decode(s))).convert("RGBA")
    z = Image.new("RGB", (124, 112), (120, 121, 130))
    z.paste(i, (int(62 + x), int(88 + y)), i)
    return z


def _fit(b, name, k):
    """Vote for slender foreground voxels, then fit a robust 3D axis."""
    town = b == "RobinTown"
    images = []
    for d in range(16):
        i = np.array(_sprite(b, name, k, d))
        fg = (
            (i != [120, 121, 130]).any(2)
            & (i != [0, 251, 0]).any(2)
            & (i != [0, 0, 255]).any(2)
        )
        dt = distance_transform_edt(fg)
        color = (
            ((i[:, :, 2] > 110) & (i[:, :, 0] > 80) & (i[:, :, 1] > 90))
            if town
            else ((i[:, :, 0] > 100) & (i[:, :, 1] > 70))
        )
        images.append(
            maximum_filter(
                np.where(fg, np.where(dt < 1.5, 0.28 + 1.6 * color, 0), -0.8), size=3
            )
            if town
            else np.where(fg, np.where(dt < 2.1, 1 + 0.6 * color, 0.12), -1.6)
        )
    images = np.array(images)

    def score(points):
        uv = np.floor(points @ P.transpose(0, 2, 1) + [62, 88]).astype(int)
        q = images[
            np.arange(16)[:, None], uv[:, :, 1].clip(0, 111), uv[:, :, 0].clip(0, 123)
        ]
        return q.mean(0)

    # Coarse to fine search in sprite pixels.
    pts = np.mgrid[-54:55:4, 0:86:4, -54:55:4].reshape(3, -1).T
    s = score(pts)
    pts = pts[s > (0.03 if town else -0.62)]
    grid = np.mgrid[-2:2, -2:2, -2:2].reshape(3, -1).T
    pts = (pts[:, None] + grid).reshape(-1, 3)
    s = score(pts)
    pts = pts[s > (0.65 if town else 0.36)]
    s = s[s > (0.65 if town else 0.36)]
    if len(pts) < 8:
        return
    # Seed line candidates across visible portions of the shaft.
    rng = np.random.default_rng(42)
    pairs = rng.choice(len(pts), (500, 2), p=s**3 / (s**3).sum())
    v = pts[pairs[:, 1]] - pts[pairs[:, 0]]
    L = np.linalg.norm(v, axis=1)
    mask = L > (6 if town else 10)
    if not mask.any():
        return
    v = v[mask] / L[mask, None]
    rel = pts[None] - pts[pairs[mask, 0], None]
    along = (rel * v[:, None]).sum(2)
    d = (rel**2).sum(2) - along**2
    weight = np.exp(-d / 5) * s**2
    j = np.argmax(weight.sum(1))
    w = weight[j]
    for _ in range(3):
        center = np.average(pts, 0, w)
        delta = pts - center
        axis = np.linalg.eigh((delta.T * w) @ delta)[1][:, -1]
        pos = delta @ axis
        w = s**2 * np.exp(-((delta**2).sum(1) - pos**2) / 4)
    ends = pts[w > 0.04] @ axis
    return (
        np.array([center + axis * (x - center @ axis) for x in [min(ends), max(ends)]]),
        w.sum(),
    )


def _cache_path(bank, action):
    key = _catalog()[bank]["actions"][action]["id"]
    source = CAST / "CastViewer/assets" / bank.encode().hex() / f"{key}.js"
    token = hashlib.sha256(source.read_bytes()).hexdigest()
    return CAST.parent / "audit/robin/lines" / f"v1-{token}.json"


def _measurements(bank, action, n):
    cache = _cache_path(bank, action)
    if cache.exists():
        data = json.loads(cache.read_bytes())
        if len(data) == n:
            return [(np.array(x[0]), x[1]) if x else None for x in data]
    data = []
    for k in range(n):
        line = _fit(bank, action, k)
        data.append((line[0].round(2).tolist(), round(line[1])) if line else None)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(data))
    return [(np.array(x[0]), x[1]) if x else None for x in data]


def _unit(a):
    return a / max(1e-8, np.linalg.norm(a))


def _swing(a, b):
    a, b = _unit(a), _unit(b)
    v = np.cross(a, b)
    if np.linalg.norm(v) < 1e-7:
        if a @ b > 0:
            return np.eye(3)
        v = np.cross(a, np.eye(3)[np.argmin(abs(a))])
    return Rot.from_rotvec(_unit(v) * np.arccos(np.clip(a @ b, -1, 1))).as_matrix()


def _reach(side, target, world, tracks, k):
    """Two-bone IK retaining the authored elbow pole and a palm offset."""
    clavicle, arm, fore, hand = [
        side + s for s in ("Shoulder", "Arm", "ForeArm", "Hand")
    ]
    shoulder, elbow, wrist = [world[n][:3, 3] for n in (arm, fore, hand)]
    a, b = np.linalg.norm(elbow - shoulder), np.linalg.norm(wrist - elbow) + 0.05
    line = _unit(target - shoulder)
    length = np.clip(
        np.linalg.norm(target - shoulder), abs(a - b) + 0.002, a + b - 0.002
    )
    end = shoulder + line * length
    bend = elbow - shoulder
    pole = _unit(bend - line * (line @ bend))
    along = (a * a + length * length - b * b) / (2 * length)
    middle = shoulder + along * line + np.sqrt(max(0, a * a - along * along)) * pole
    upper = _swing(elbow - shoulder, middle - shoulder) @ world[arm][:3, :3]
    lower = _swing(wrist - elbow, end - middle) @ world[fore][:3, :3]
    for joint, parent, child in [
        (arm, world[clavicle][:3, :3], upper),
        (fore, upper, lower),
    ]:
        tracks[joint, "rotation"][k] = Rot.from_matrix(
            np.linalg.solve(parent, child)
        ).as_quat()
    return end


def _pose(tracks, name, k, center, direction):
    tracks[name, "translation"][k] = center
    old = Rot.from_quat(tracks[name, "rotation"][k]).as_matrix()
    tracks[name, "rotation"][k] = Rot.from_matrix(
        _swing(old[:, 1], direction) @ old
    ).as_quat()


def _blade(action, k, n, world, tracks, fit):
    draw = action in ("TransitionRaisingSword", "TransitionLoweringSword")
    step = k if action == "TransitionRaisingSword" else n - 1 - k
    if draw and step < 5:
        # Keep the blade inside the scabbard until the hand crosses the belt.
        sheath = Rot.from_quat(tracks["Scabbard", "rotation"][k]).as_matrix()[:, 1]
        stored = 0 if action == "TransitionRaisingSword" else n - 1
        ref = Rot.from_quat(tracks["Sword", "rotation"][stored]).as_matrix()[:, 1]
        axis = -sheath if sheath @ ref < 0 else sheath
        base = tracks["Scabbard", "translation"][k]
        offset = (
            tracks["Sword", "translation"][stored]
            - tracks["Scabbard", "translation"][stored]
        )
        center = base + offset
        if step > 0:
            wrist = world["RightHand"][:3, 3]
            _reach(
                "Right", wrist + (center - wrist) * min(1, step / 3), world, tracks, k
            )
        _pose(tracks, "Sword", k, center, axis)
        return
    if draw and step == 5:
        # First exposed frame is a foreshortened blade above the brow.
        grip = np.array([0.22, 1.52, 0.47])
        axis = _unit(np.array([0.06, 0.7, 0.71]))
    elif fit is not None:
        (a, b), support = fit
        length = np.linalg.norm(b - a)
        if support < 105 or length < 14:
            return
        # The grip is at the shoulder end of the blade. Discard outlying
        # projections where the same line also intersects the body.
        shoulder = world["RightArm"][:3, 3] * 32
        wrist = world["RightHand"][:3, 3] * 32

        def cost(p):
            return np.linalg.norm(p - shoulder) + 0.2 * np.linalg.norm(p - wrist)

        if cost(a) > cost(b):
            a, b = b, a
        axis = _unit(b - a)
        if length > 31 and cost(b) < 28:
            return
        grip = b / 32 - axis * 0.79
    else:
        return
    end = _reach("Right", grip, world, tracks, k)
    _pose(tracks, "Sword", k, end, axis)


def _staff(action, k, n, world, tracks, fit):
    if fit is None:
        return
    (a, b), support = fit
    if support < 125 or not 54 < np.linalg.norm(a - b) < 76:
        return
    center = (a + b) / 64
    axis = _unit(b - a)
    old = Rot.from_quat(tracks["Staff", "rotation"][k]).as_matrix()[:, 1]
    # The two ends are interchangeable. Keep the interpolated swing short.
    prior = Rot.from_quat(tracks["Staff", "rotation"][max(0, k - 1)]).as_matrix()[:, 1]
    if prior @ axis < 0:
        axis = -axis

    def take(side, amount):
        return _reach(side, center + amount * axis, world, tracks, k)

    combat = (
        "Sword" in action
        or "Smalltalk" in action
        or action in ("Provoking", "HittingTarget")
    )
    if action.startswith("WaitingUprightBored"):
        center[1] = max(center[1], 1.061 * abs(axis[1]))
        take("Left", 0.28 * np.sign(axis[1]))
    elif "Bored" in action:
        step = k if action.endswith("Bored") else 5 - k
        if step in (1, 2, 3, 4, 5):
            take("Right", -0.12 * np.sign(axis[1]))
        if step >= 4:
            take("Left", 0.28 * np.sign(axis[1]))
    elif combat:
        draw = action in ("TransitionRaisingSword", "TransitionLoweringSword")
        step = k if action == "TransitionRaisingSword" else n - 1 - k
        if draw and step == 0:
            _pose(tracks, "Staff", k, center, axis)
            return
        hands = [world[side + "Hand"][:3, 3] for side in ("Right", "Left")]
        along = np.clip([(p - center) @ axis for p in hands], -0.35, 0.35)
        if draw and step < 4:
            take("Right", along[0])
        else:
            mid = np.clip(np.mean(along), -0.2, 0.2)
            half = np.clip(abs(along[1] - along[0]) * 0.5, 0.16, 0.29)
            sign = 1 if along[0] > along[1] else -1
            targets = [mid + half * sign, mid - half * sign]
            # Shift toward the common reachable region before fitting both
            # elbows. Avoid pulling one hand off the shaft during long swings.
            for side, amount in zip(("Right", "Left"), targets):
                goal = center + amount * axis
                center += take(side, amount) - goal
            for side, amount in zip(("Right", "Left"), targets):
                take(side, amount)
    else:
        # Keep stored weapons against the moving back on retargeted poses.
        oldcenter = tracks["Staff", "translation"][k]
        if abs(old @ axis) < 0.73 or np.linalg.norm(oldcenter - center) > 0.31:
            return
        center = 0.45 * center + 0.55 * oldcenter
    _pose(tracks, "Staff", k, center, axis)


def repair(bank, action, actor, tracks):
    town = bank == "RobinTown"
    name = "Sword" if town else "Staff"
    if bank not in ("RobinHood", "RobinTown") or (name, "translation") not in tracks:
        return
    if town and not (
        "Sword" in action
        or "Smalltalk" in action
        or action in ("Provoking", "HittingTarget")
    ):
        return
    n = len(tracks[name, "translation"]) - 1
    fits = _measurements(bank, action, n)
    for k in range(n):
        if not tracks[name, "scale"][k].any():
            continue
        M = actor.transforms({key: v[k] for key, v in tracks.items()})
        world = {node.name: M[i] for i, node in enumerate(actor.nodes)}
        fit = fits[k]
        (_blade if town else _staff)(action, k, n, world, tracks, fit)
