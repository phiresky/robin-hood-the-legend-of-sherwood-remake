"""Fit guard polearms and officers' swords to simultaneous sprite observations."""

import base64
import hashlib
import io
import json
import os
import tempfile
from functools import cache
from pathlib import Path

import numpy as np
from armfit import align, arm_pose
from batches import height
from fidelity import embedded_frames
from PIL import Image
from scipy.ndimage import maximum_filter, uniform_filter
from scipy.spatial.transform import Rotation

ROOT = Path(__file__).resolve().parents[3] / "output" / "cast"
VIEWER = Path(os.environ.get("CAST_VIEWER", ROOT / "CastViewer")) / "assets"
theta = (8 - np.arange(16)) * np.pi / 8
c, s = np.cos(theta), np.sin(theta)
P = (
    np.array([[c, 0 * s, s], [-0.54464 * s, -0.83867 * c**0, 0.54464 * c]])
    .transpose(2, 0, 1)
    .astype("f")
)
N = np.cross(*P[0])


def cloud(frames, sword=False):
    """Carve a sparse visual hull and weight the narrow, exposed surfaces."""
    maps = np.zeros((16, 200, 200), np.float32)
    detail = np.zeros_like(maps)
    for d, (x, y, src) in enumerate(frames):
        im = np.asarray(Image.open(io.BytesIO(base64.b64decode(src))).convert("RGBA"))
        h, w = im.shape[:2]
        r, g, b, a = im.transpose(2, 0, 1).astype("i2")
        mask = (a > 0) & ~(
            (r == 0) & (((g >= 248) & (b == 0)) | ((b >= 248) & (g == 0)))
        )
        thin = 1.0 - uniform_filter(mask.astype("f"), 9)
        val = (r + g + b) / 765.0
        q = thin**2 + (
            np.maximum(0, (b - r) / 255) * 0.25 + val * 0.25 if sword else 0.04
        )
        detail[d, int(y + 125) : int(y + 125) + h, int(x + 100) : int(x + 100) + w] = (
            np.where(mask, q, 0)
        )
        maps[d, int(y + 125) : int(y + 125) + h, int(x + 100) : int(x + 100) + w] = mask
    maps = maximum_filter(maps, size=(1, 3, 3))
    detail = maximum_filter(detail, size=(1, 3, 3))
    yy, xx = np.nonzero(maps[0])
    pts = np.stack([xx - 99.5, yy - 124.5], axis=1).astype("f") @ P[0]
    pts = (pts[:, None] + N * np.arange(-96, 95, 2, dtype="f")[:, None]).reshape(-1, 3)
    for d in (4, 8, 12, 2, 6, 10, 14):
        px = pts @ P[d].T
        x, y = np.floor(px + [100, 125]).astype("i").T
        pts = pts[maps[d, y.clip(0, 199), x.clip(0, 199)] > 0]
    px = pts @ P.reshape(32, 3).T
    x, y = np.floor(px.reshape(-1, 16, 2) + [100, 125]).astype("i").transpose(2, 0, 1)
    w = detail[np.arange(16), y, x].mean(1)
    return pts, w


def fit(frames, sword):
    """Fit a robust line to likely weapon points with deterministic samples."""
    pts, w = cloud(frames, sword)
    if len(pts) < 20:
        return None
    ids = np.argsort(w)[-min(len(w), 900) :]
    p = pts[ids]
    w = w[ids] ** 4
    rng = np.random.default_rng(42)
    a, b = p[rng.choice(len(p), (2, 150), p=w / w.sum())]
    n = b - a
    l = np.linalg.norm(n, axis=1)
    ok = l > (6 if sword else 20)
    if not ok.any():
        return None
    a = a[ok]
    n = n[ok] / l[ok, None]
    dist = np.maximum(
        0,
        (p**2).sum(1)[:, None]
        + (a * a).sum(1)
        - 2 * p @ a.T
        - (p @ n.T - (a * n).sum(1)) ** 2,
    )
    j = np.argmax(w @ np.exp(-dist / 12))
    d = n[j]
    m = a[j]
    for _ in range(4):
        res = p - m
        wt = w * np.exp(-(np.linalg.norm(np.cross(res, d), axis=1) ** 2) / 9)
        m = np.average(p, 0, wt)
        d = np.linalg.eigh(((p - m) * wt[:, None]).T @ (p - m))[1][:, -1]
    sel = np.linalg.norm(np.cross(p - m, d), axis=1) < 2.1
    ts = (p[sel] - m) @ d
    # Discard disconnected fragments beyond the visible weapon.
    if len(ts) < 2:
        return None
    ts = np.sort(ts)
    parts = np.split(ts, np.where(np.diff(ts) > 4)[0] + 1)
    seg = max(parts, key=len) if sword else ts
    l, h = seg[0], seg[-1]
    if h - l < 12:
        return None
    expanded = pts[np.linalg.norm(np.cross(pts - m, d), axis=1) < 4.5]
    hist = np.histogram((expanded - m) @ d, bins=12, range=(l, h))[0]
    # The sword guard is broader than the point. Spears and axes have a
    # broader head than butt, with a narrow taper on the last few pixels.
    if sword:
        sign = np.sign(hist[:3].sum() - hist[-3:].sum())
    else:

        def tip(t):
            return t[2] - 0.5 * (t[0] + t[3]) + 0.25 * (t[1] - t[0])

        sign = np.sign(tip(hist[::-1]) - tip(hist))
    return m + d * (l + h) / 2, d * (sign or 1), h - l, wt.sum()


@cache
def catalog():
    return json.loads((ROOT / "work/roster.json").read_text())


@cache
def observations(bank, action):
    e = catalog()[bank]["actions"][action]
    path = VIEWER / bank.encode().hex() / f"{e['id']}.js"
    key = hashlib.sha256(b"guard_v3" + path.read_bytes()).hexdigest()
    directory = ROOT / "work" / "guard_fit"
    directory.mkdir(exist_ok=True, parents=True)
    file = directory / (key + ".json")
    if file.exists():
        return [
            None if v is None else (np.array(v[:3]), np.array(v[3:6]), *v[6:])
            for v in json.loads(file.read_text())
        ]
    frames = embedded_frames(VIEWER, bank, e["id"])
    if len(frames) != 16 or any(len(row) != e["poses"] for row in frames):
        return []
    results = [fit(group, bank.startswith("O")) for group in zip(*frames)]
    entries = [
        None if row is None else np.r_[*row].astype(float).tolist() for row in results
    ]
    with tempfile.NamedTemporaryFile("w", dir=directory, delete=False) as out:
        json.dump(entries, out)
    Path(out.name).replace(file)
    return [
        None if row is None else (np.array(row[:3]), np.array(row[3:6]), *row[6:])
        for row in entries
    ]


def orientations():
    # Allow a lean toward the weapon and a turn around the pelvis.
    turns = (
        np.array(
            np.meshgrid(
                np.arange(-40, 50, 10), np.arange(-84, 85, 12), np.arange(-30, 31, 10)
            )
        )
        .reshape(3, -1)
        .T
    )
    return Rotation.from_euler(
        "yxz", turns[:, [1, 0, 2]], degrees=True
    ).as_matrix(), np.sum((turns * [0.065, 0.024, 0.094]) ** 2, axis=1)


TURNS, PENALTY = orientations()


def body_fit(actor, tracks, i, M, goals, reach, px):
    pivot = M[actor.names["Spine02"], :3, 3]
    score = PENALTY.copy()
    for side, target in goals.items():
        joint = M[actor.names[side + "Arm"], :3, 3]
        gap = np.linalg.norm(TURNS @ (joint - pivot) + pivot - target, axis=1)
        score += np.maximum(0, (gap - reach[side] * 0.88) * px) ** 2
    best = TURNS[np.argmin(score)]

    def rotate(name, parent, R):
        child = M[actor.names[name], :3, :3]
        q = np.linalg.solve(M[actor.names[parent], :3, :3], R @ child)
        tracks[name, "rotation"][i] = Rotation.from_matrix(q).as_quat()

    rotate("Spine02", "Hips", best)
    rotate(
        "neck",
        "Spine",
        Rotation.from_rotvec(
            -0.72 * Rotation.from_matrix(best).as_rotvec()
        ).as_matrix(),
    )
    return actor.transforms({k: v[i] for k, v in tracks.items()})


def direction(action, axis, previous):
    if previous is not None and abs(axis @ previous) > 0.2:
        return axis if axis @ previous >= 0 else -axis
    if (
        action.startswith(
            ("Strik", "Execut", "Provok", "Parrying", "TransitionWaitingSword")
        )
        and abs(axis[2]) > 0.65
    ):
        return axis if axis[2] > 0 else -axis
    if "Climbing" not in action and not any(
        k in action for k in ("Falling", "Dying", "StandingUp")
    ):
        if abs(axis[1]) > 0.35 and not any(
            k in action for k in ("Sword", "Alerted", "Smalltalk")
        ):
            return axis if axis[1] > 0 else -axis
        if abs(axis[2]) > 0.7:
            return axis if axis[2] > 0 else -axis
    return axis


def repair(bank, action, actor, tracks):
    sword = bank.startswith("O")
    prop = "Sword" if sword else "Pole"
    if (prop, "translation") not in tracks:
        return
    # Each palette family has identical anchors, frame counts and sprite bounds.
    # Solve once per family and re-fit the IK to each variant's own proportions.
    ref = bank[:-2] + ("02" if bank.startswith("Officer") else "00")
    if action not in catalog()[ref]["actions"]:
        return
    rows = observations(ref, action)
    if not rows:
        return
    total = len(rows)
    if total + 1 != len(tracks[prop, "rotation"]):
        return
    bind = actor.transforms()
    # Compute once per actor even when repairing hundreds of clips.
    if not hasattr(actor, "guard_height"):
        actor.guard_height = np.ptp(actor.skin(bind)[:, 1])
    H = actor.guard_height
    px = height(bank) / H
    reach = {}
    for side in ("Right", "Left"):
        pts = [
            bind[actor.names[side + name], :3, 3] for name in ("Arm", "ForeArm", "Hand")
        ]
        reach[side] = np.linalg.norm(np.diff(pts, axis=0), axis=1).sum() + 0.032 * H
    previous = None
    draw = action in ("TransitionRaisingSword", "TransitionLoweringSword")
    fight = any(k in action for k in ("Sword", "Smalltalk", "Menacing", "Provoking"))
    alarm = "Alerted" in action or action in ("TransitionCharging", "LeaningOut")
    for i, row in enumerate(rows):
        if sword and not fight:
            continue
        M = actor.transforms({k: v[i] for k, v in tracks.items()})
        # In the seated recovery the bare blade vanishes for four frames.
        # Avoid sweeping it through the body between the two exposed poses.
        if sword and action == "StandingUpSword" and 1 <= i <= 4:
            tracks[prop, "scale"][i] = 0
            continue
        if sword and draw:
            # First reach for the hilt. Leave the scabbard at the belt.
            k = i if "Raising" in action else total - 1 - i
            if k <= 4:
                sheath = Rotation.from_quat(
                    tracks["Scabbard", "rotation"][i]
                ).as_matrix()[:, 1]
                pos = tracks["Scabbard", "translation"][i] + sheath * H * (
                    0.059 + 0.05 * max(0, k - 2)
                )
                tracks[prop, "translation"][i] = pos
                tracks[prop, "rotation"][i] = Rotation.from_matrix(
                    align(np.array([0.0, 1.0, 0.0]), -sheath)
                ).as_quat()
                if k:
                    start = M[actor.names["RightHand"], :3, 3]
                    target = start + (pos - start) * min(1, k / 2)
                    M = body_fit(actor, tracks, i, M, {"Right": target}, reach, px)
                    set_arm(actor, tracks, i, M, bind, H, "Right", target)
                continue
        if row is None:
            continue
        center, d, length, quality = row
        if sword:
            if quality < 5 or not 19 <= length <= 45:
                continue
            # A wrist cannot reach the opposite end of the blade.
            shoulder = M[actor.names["RightArm"], :3, 3] * px
            if (center - shoulder) @ d < -4:
                d = -d
            goals = {"Right": (center - d * (length / 2 - 5)) / px}
        else:
            large = bank.startswith("Guard A")
            size = 85 if large else 66
            if quality < 3 or abs(length - size) > 13:
                continue
            d = direction(action, d, previous)
            previous = d
            lost = any(
                k in action
                for k in (
                    "Falling",
                    "Climbing",
                    "BeingDropped",
                    "Dying",
                    "StandingUp",
                    "BeingStrangled",
                    "Wriggle",
                )
            )
            both = (fight or alarm) and not lost
            if lost:
                goals = {}
            elif both:
                # The leading fist supports the shaft while the rear hand
                # provides leverage. Slide along it when thrusting.
                mid = center - (d * min(24, max(4, center @ d - 32 * d[1] - 3)))
                goals = {"Right": (mid - 7 * d) / px, "Left": (mid + 7 * d) / px}
            else:
                side = "Right" if large else "Left"
                wrist = M[actor.names[side + "Hand"], :3, 3] * px
                goals = {
                    side: (center + d * np.clip((wrist - center) @ d, -17, 17)) / px
                }
        if goals:
            M = body_fit(actor, tracks, i, M, goals, reach, px)
            shift = np.zeros(3)
            for _ in range(10):
                for side, target in goals.items():
                    delta = target + shift - M[actor.names[side + "Arm"], :3, 3]
                    dist = np.linalg.norm(delta)
                    if dist > reach[side] * 0.99:
                        shift -= delta * (1 - reach[side] * 0.99 / dist)
            for side, target in goals.items():
                set_arm(actor, tracks, i, M, bind, H, side, target + shift)
            center = center + px * shift
        if sword:
            pos = goals["Right"] + shift
            # Keep the blade legible when the edge turns toward the camera.
            tracks[prop, "scale"][i] *= [1.15, 1.08, 1.65]
        else:
            pos = (center - 5 * d) / px
            # The original shafts measure 85 and 66 pixels including tips.
            tracks[prop, "scale"][i] = size / (px * H * (1.606 if large else 1.256))
        tracks[prop, "translation"][i] = pos
        orientation = Rotation.from_matrix(align(np.array([0.0, 1.0, 0.0]), d))
        if not sword and large:
            # The halberd's broad edge faces sideways in the side elevation.
            orientation = orientation * Rotation.from_euler("y", 90, degrees=True)
        tracks[prop, "rotation"][i] = orientation.as_quat()


def set_arm(actor, tracks, i, M, bind, H, side, target):
    pole = np.array([-1 if side == "Right" else 1, -1.2, -0.55])
    for (node, path), mat in arm_pose(actor, M, bind, H, side, target, pole).items():
        tracks[actor.nodes[node].name, path][i] = Rotation.from_matrix(mat).as_quat()
