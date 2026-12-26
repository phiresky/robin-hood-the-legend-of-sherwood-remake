"""Measure melee axes in the sixteen original views, then keep the palms on the grip."""

import base64
import io
import json
from functools import cache
from pathlib import Path

import numpy as np
from armfit import arm_pose
from batches import height
from fidelity import embedded_frames
from PIL import Image
from scipy.ndimage import gaussian_filter
from scipy.spatial.transform import Rotation

CAST = Path(__file__).resolve().parents[3] / "output/cast"
# Shaft extension beyond the grip in native sprite pixels.
WEAPONS = {
    "MerryManA": ("Sword", 25),
    "MerryManB": ("Pole", 30),
    "MerryManC": ("Club", 22),
    "Trainer": ("Sword", 18),
}


@cache
def catalog():
    return json.loads((CAST / "work/roster.json").read_bytes())


@cache
def projection():
    yaw = (8 - np.arange(16)) * np.pi / 8
    c, s = np.cos(yaw), np.sin(yaw)
    return np.stack(
        [
            np.stack((c, 0 * c, s), 1),
            np.stack((-0.545 * s, -0.839 + 0 * c, 0.545 * c), 1),
        ],
        axis=2,
    )


def evidence(frames, k, club):
    # Bright thin objects receive a stronger vote than a similarly colored
    # patch of clothing. Discount the solid torso and exclude keyed shadows.
    field = np.zeros((16, 200, 200), "f")
    for j in range(16):
        x, y, encoded = frames[j][k]
        with Image.open(io.BytesIO(base64.b64decode(encoded))) as im:
            r, g, b = np.asarray(im.convert("RGB")).transpose(2, 0, 1)
        body = (r != 0) | ((g != 251) & (b != 255))
        bright = (b >= (40 if club else 60)) & (r >= 95) & body
        thick = gaussian_filter(body.astype("f"), 2.6)
        score = gaussian_filter(bright * ((1.38 if club else 1.1) - thick), 1.25)
        top, left = round(y) + 120, round(x) + 100
        # Exceptional actions can move outside the standing actor's volume.
        if 0 <= top <= 200 - len(r) and 0 <= left <= 200 - r.shape[1]:
            field[j, top : top + len(r), left : left + r.shape[1]] = score
    return field


def votes(field, points):
    uv = np.floor(points @ projection()).astype("i4").clip(-79, 79)
    return field[np.arange(16)[:, None], uv[:, :, 1] + 120, uv[:, :, 0] + 100].mean(0)


@cache
def sphere():
    i = np.arange(720)
    y = (i + 0.5) / 360 - 1
    r = np.sqrt(1 - y * y)
    a = i * 2.39996323
    return np.stack([r * np.cos(a), y, r * np.sin(a)], 1)


def unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-8)


@cache
def volume():
    points = np.mgrid[-54:55:2, 4:79:2, -46:59:2].reshape(3, -1).T
    uv = np.floor(points @ projection()).astype("i4")
    return points, (
        np.arange(16, dtype="i4")[:, None] * 40000
        + (uv[:, :, 1] + 120) * 200
        + uv[:, :, 0]
        + 100
    )


def fit(field, origin, axis, length, pole, attack):
    # Triangulate bright distal features independently of the current
    # hand location. During a swing the animated wrist may be far away.
    peak = np.zeros(3)
    if attack:
        grid, locations = volume()
        score = field.ravel()[locations].mean(0)
        radius = np.hypot(grid[:, 0], grid[:, 2])
        score *= np.clip((radius - 7) / 14, 0.28, 1)
        peak = grid[score.argmax()]
    samples = np.linspace(0.62 if pole else 0.31, 0.97, 6) * length

    def rank(p, d):
        pts = p[:, None] + d[:, None] * samples[None, :, None]
        scores = votes(field, pts.reshape(-1, 3)).reshape(len(d), -1)
        affinity = 0.014 * (d @ axis) - 0.00015 * ((p - origin) ** 2).sum(1)
        return scores.mean(1) + affinity

    dirs = sphere()
    if np.linalg.norm(peak[[0, 2]]) > 25:
        pos = np.vstack(
            (np.broadcast_to(origin, dirs.shape), peak - 0.78 * length * dirs)
        )
        dirs = np.vstack((dirs, dirs))
    else:
        pos = np.broadcast_to(origin, dirs.shape)
    rng = np.random.default_rng(42)
    for radius in (4.0, 2.0, 1.0, 0.5):
        ranks = rank(pos, dirs)
        take = np.argpartition(ranks, -20)[-20:]
        noise = rng.normal(size=(20, 10, 6)) * radius
        noise[:, 0] = 0
        pos = (pos[take, None] + noise[:, :, :3]).reshape(-1, 3)
        dirs = unit((dirs[take, None] + noise[:, :, 3:] / length).reshape(-1, 3))
    scores = rank(pos, dirs)
    i = scores.argmax()
    return pos[i], dirs[i], scores[i]


def palm(actor, world, side, h):
    p, e = (world[actor.names[side + n], :3, 3] for n in ("Hand", "ForeArm"))
    return p + 0.032 * h * unit(p - e)


def reach(actor, world, bind, tracks, k, side, target, h):
    n = actor.names
    shoulder = world[n[side + "Arm"], :3, 3]
    pole = world[n[side + "ForeArm"], :3, 3] - shoulder
    if np.linalg.norm(np.cross(pole, target - shoulder)) < 0.002:
        pole = np.array([-0.8 if side == "Right" else 0.8, -0.6, -0.4])
    result = arm_pose(actor, world, bind, h, side, target, pole)
    for (i, prop), matrix in result.items():
        key = actor.nodes[i].name, prop
        tracks[key][k] = Rotation.from_matrix(matrix).as_quat()


def repair(bank, action, actor, tracks):
    if bank in ("Godwin", "Allan"):
        if action == "Pointing":
            point(bank, actor, tracks)
        return
    if bank not in WEAPONS:
        return
    tool, length = WEAPONS[bank]
    if (tool, "rotation") not in tracks:
        return
    melee = any(w in action for w in ("Sword", "Menacing", "Smalltalk", "Provoking"))
    if bank == "MerryManA" and not melee:
        return
    if "ClimbingLadder" in action:
        # In profile and frontal views the right hand carries the tool
        # across the ladder. Keep the left hand free to reach another rung.
        h = np.ptp(actor.skin(actor.transforms())[:, 1])
        count = len(tracks[tool, "rotation"]) - 1
        for k in range(count):
            pose = actor.transforms({q: v[k] for q, v in tracks.items()})
            grip = palm(actor, pose, "Right", h)
            high = np.clip((grip[1] / h - 0.65) * 4, 0, 1)
            if tool == "Pole":
                d = unit(np.array([1.0, 0.32 * high - 0.08, -0.12]))
                grip += 0.11 * d
            else:
                d = unit(np.array([0.56 + 0.5 * high, 0.9 - 0.3 * high, -0.29]))
            tracks[tool, "translation"][k] = grip
            tracks[tool, "rotation"][k] = Rotation.from_quat(
                np.r_[np.cross([0, 1, 0], d), 1 + d[1]]
            ).as_quat()
        return
    if any(
        w in action
        for w in (
            "Corpse",
            "Drinking",
            "Tying",
            "WakingUp",
            "Rolling",
            "Taking",
            "Wriggle",
            "Dying",
            "Falling",
            "Climbing",
        )
    ):
        return
    bind = actor.transforms()
    h = np.ptp(actor.skin(bind)[:, 1])
    scale = height(bank) / h
    meta = catalog()[bank]["actions"][action]
    frames = embedded_frames(CAST / "CastViewer/assets", bank, meta["id"])
    pole = tool == "Pole"
    pos = tracks[tool, "translation"]
    rot = tracks[tool, "rotation"]
    attack = action.startswith(("Striking", "Executing", "Hitting"))
    count = meta["poses"]
    draws = action in ("TransitionRaisingSword", "TransitionLoweringSword")
    moving = action.startswith(("Walking", "Running", "Turning", "Waiting", "Strafing"))
    targets = {}
    for k in range(count):
        step = count - 1 - k if action == "TransitionLoweringSword" else k
        if bank == "MerryManA" and draws:
            # First four frames reach across the body. The blade then clears
            # the sheath, rises above the shoulder and lowers into guard.
            belt = tracks["Scabbard", "translation"][k]
            sheath = Rotation.from_quat(tracks["Scabbard", "rotation"][k]).apply(
                [0, 1, 0]
            )
            hilt = belt + 0.059 * h * sheath
            if step < 4:
                pos[k] = hilt
                rot[k] = Rotation.from_quat(
                    np.r_[np.cross([0, 1, 0], -sheath), 1 - sheath[1]]
                ).as_quat()
                if step:
                    world = actor.transforms({q: v[k] for q, v in tracks.items()})
                    right = palm(actor, world, "Right", h)
                    reach(
                        actor,
                        world,
                        bind,
                        tracks,
                        k,
                        "Right",
                        right + (hilt - right) * step / 3,
                        h,
                    )
                continue
            if step < 7:
                t = (step - 3) / 3
                p = hilt * scale + t * np.array([-9, 12, 12])
                targets[k] = (
                    p,
                    unit((1 - t) * (-sheath) + t * np.array([0.78, 0.48, 0.53])),
                )
                continue
        if bank == "Trainer" and not melee and moving:
            # Wooden practice blade hangs low in idle, rising on the run.
            if "Running" in action:
                targets[k] = np.array([-9, 35, 9]), unit(np.array([0.18, 0.93, 0.3]))
            else:
                targets[k] = np.array([-10, 23, 4]), unit(np.array([-0.05, 0.23, 0.98]))
            continue
        if tool == "Sword" and action == "ParryingSword":
            targets[k] = np.array([-8, 28, 12]), unit(np.array([0.2, 0.92, 0.42]))
            continue
        if not (attack or melee or moving or draws or "Crouch" in action):
            continue
        axis = Rotation.from_quat(rot[k]).apply([0, 1, 0])
        field = evidence(frames, k, tool == "Club")
        p, d, score = fit(field, pos[k] * scale, axis, length, pole, attack)
        if score < (0.105 if tool == "Club" else 0.065):
            continue
        if tool == "Sword" and moving and melee and d[1] < 0.25:
            continue
        targets[k] = p, d

    # Occlusion can briefly favor the helmet or quiver. Reject isolated
    # reversals when adjacent views of the same motion agree.
    for k in range(1, count - 1):
        if all(j in targets for j in (k - 1, k, k + 1)):
            pa, a = targets[k - 1]
            pb, b = targets[k + 1]
            _, middle = targets[k]
            if a @ b > 0.35 and middle @ unit(a + b) < 0.1:
                targets[k] = (pa + pb) * 0.5, unit(a + b)
    for k, (p, d) in targets.items():
        if moving or not (attack or draws):
            # Suppress per-frame jitter during cyclic locomotion.
            nearby = [targets[j] for j in (k - 1, k, k, k + 1) if j in targets]
            p = np.mean([q for q, _ in nearby], axis=0)
            d = unit(np.mean([v for _, v in nearby], axis=0))
        world = actor.transforms({q: v[k] for q, v in tracks.items()})
        prev = Rotation.from_quat(rot[k])
        axis = prev.apply([0, 1, 0])
        target = p / scale
        reach(
            actor,
            world,
            bind,
            tracks,
            k,
            "Right",
            target + (0.11 if pole else 0) * d,
            h,
        )
        after = actor.transforms({q: v[k] for q, v in tracks.items()})
        grip = palm(actor, after, "Right", h)
        if pole:
            reach(actor, world, bind, tracks, k, "Left", grip - 0.37 * d, h)
            after = actor.transforms({q: v[k] for q, v in tracks.items()})
            left = palm(actor, after, "Left", h)
            d = unit(grip - left)
            grip = (grip + left) / 2 + 0.075 * d
        pos[k] = grip
        if axis @ d > -0.99999:
            correction = Rotation.from_quat(np.r_[np.cross(axis, d), 1 + axis @ d])
            rot[k] = (correction * prev).as_quat()


def point(bank, actor, tracks):
    """Match the visible pointing hand in the front and right profile views."""
    bind = actor.transforms()
    h = np.ptp(actor.skin(bind)[:, 1])
    scale = height(bank) / h
    poses = (
        [(27, 4), (29, 13), (35, 19), (42, 22)]
        if bank == "Godwin"
        else [(32, 11), (36, 16), (42, 19)]
    )
    for k, (y, z) in enumerate(poses + poses[::-1]):
        world = actor.transforms({q: v[k] for q, v in tracks.items()})
        reach(actor, world, bind, tracks, k, "Right", np.array([-7, y, z]) / scale, h)
