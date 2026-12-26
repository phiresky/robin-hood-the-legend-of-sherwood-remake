"""Reconstruct melee implements and hand targets from synchronized sprite views."""

import json
from functools import lru_cache
from pathlib import Path

import numpy as np
from armfit import align, arm_pose, unit
from batches import height
from fidelity import embedded_frames, load
from scipy.ndimage import maximum_filter, uniform_filter
from scipy.spatial.transform import Rotation

CAST = Path(__file__).resolve().parents[3] / "output/cast"
ASSETS = CAST / "CastViewer/assets"


@lru_cache(maxsize=1)
def _catalog():
    path = CAST / "work/roster.json"
    return json.loads((path if path.exists() else CAST / "roster.json").read_text())


S = 192
ang = (8 - np.arange(16)) * np.pi / 8
c, s = np.cos(ang), np.sin(ang)
P = np.stack(
    [np.c_[c, 0 * c, s], np.c_[-0.54464 * s, -0.83867 + 0 * c, 0.54464 * c]], 1
)


def _evidence(b, a, f):
    maps = np.zeros((16, S, S), "f")
    idx = _catalog()[b]["actions"][a]["id"]
    support = np.zeros_like(maps) if b == "Scatlock" else None
    candidates = []
    for d, fr in enumerate(embedded_frames(ASSETS, b, idx)):
        x, y, _ = fr[f]
        rgba, m = load((ASSETS, b, idx, d, f, x, y))
        rgb = rgba[:, :, :3].astype("f")
        luma = rgb.mean(2)
        silver = (luma > 85) & (np.ptp(rgb, axis=2) < 53) & m
        cov = uniform_filter(m.astype("f"), 5, mode="constant")
        score = (
            silver
            * (0.65 + 0.35 * np.clip((luma - 90) / 100, 0, 1))
            * np.clip(1.38 - cov * 1.25, 0, 1)
        )
        row, col = np.where(score > 0.28)
        xy = np.c_[col + x + 0.5, row + y + 0.5]
        candidates.append(xy)
        h, w = m.shape
        xx, yy = int(x) + S // 2, int(y) + S // 2
        if min(xx, yy) < 0 or xx + w > S or yy + h > S:
            raise ValueError((b, a, f, d, "outside projection grid"))
        maps[d, yy : yy + h, xx : xx + w] = score
        if support is not None:
            blue = rgb[:, :, 2] > rgb[:, :, 0] + 25
            support[d, yy : yy + h, xx : xx + w] = m * (0.4 + 0.4 * blue + 0.6 * silver)
    return maps, candidates, support


def blade(b, a, f):
    """Return base XYZ, tip XYZ, support and length in native pixels, or None."""
    maps, points, _ = _evidence(b, a, f)
    return _line(maps, points, False)


def _line(maps, points, axe):
    votes = maximum_filter(maps, size=(1, 3, 3)) * 0.75 + maps * 0.25
    pts = []
    for i in range(8):
        j = i + 4
        xy, uv = points[i], points[j]
        if not (len(xy) and len(uv)):
            continue
        # project using both horizontal coordinates and y average
        z = (
            (xy[:, None, 1] + 0.54464 * uv[None, :, 0])
            + (uv[None, :, 1] - 0.54464 * xy[:, None, 0])
        ) / (-2 * 0.83867)
        l, r = np.where(
            np.abs(xy[:, None, 1] + 0.54464 * uv[None, :, 0] + 0.83867 * z) < 0.8
        )
        pts.extend(
            np.c_[
                c[i] * xy[l, 0] + s[i] * uv[r, 0],
                z[l, r],
                s[i] * xy[l, 0] - c[i] * uv[r, 0],
            ]
        )
    if len(pts) < 8:
        return
    pts = np.array(pts)
    q = np.floor(pts @ P.transpose(0, 2, 1) + S // 2).astype(int).clip(0, S - 1)
    w = votes[np.arange(16)[:, None], q[:, :, 1], q[:, :, 0]].sum(0)
    keep = w > max(3.0, w.max() * 0.56)
    if axe:
        keep &= (pts[:, 1] > 14) & (np.hypot(pts[:, 0], pts[:, 2]) > 11)
    if keep.sum() < 6:
        return
    pts = pts[keep]
    w = w[keep]
    center = np.average(pts, 0, weights=w)
    axis = np.linalg.svd((pts - center) * w[:, None], full_matrices=False)[2][0]
    t = (pts - center) @ axis
    lo, hi = np.percentile(t, [2, 98])
    p1, p2 = center + lo * axis, center + hi * axis
    shoulder = np.array([-5, 40, 0])
    if np.linalg.norm(p1 - shoulder) > np.linalg.norm(p2 - shoulder):
        p1, p2 = p2, p1
    return np.r_[p1, p2, w.mean(), hi - lo]


def _axe(bank, action, k):
    maps, points, support = _evidence(bank, action, k)
    row = _line(maps, points, True)
    if row is None or row[6] < 4.5 or not 8 < row[7] < 21:
        return
    head = (row[:3] + row[3:6]) * 0.5
    edge = unit(row[3:6] - row[:3])
    # Search around the blade axis for a shaft supported in every view.
    v = unit(np.cross(edge, np.eye(3)[np.argmin(abs(edge))]))
    rays = Rotation.from_rotvec(np.arange(72)[:, None] * np.pi / 36 * edge).apply(v)
    samples = head - rays[:, None] * np.arange(5, 35, 2)[None, :, None]
    q = (
        np.floor(samples.reshape(-1, 3) @ P.transpose(0, 2, 1) + S // 2)
        .astype(int)
        .clip(0, S - 1)
    )
    votes = maximum_filter(support, size=(1, 3, 3)) * 0.4 + support * 0.6
    scores = (
        votes[np.arange(16)[:, None], q[:, :, 1], q[:, :, 0]]
        .reshape(16, 72, -1)
        .mean((0, 2))
    )
    # Prefer a reachable lower hand when part of the shaft is occluded.
    scores -= 0.002 * np.linalg.norm(samples[:, -3] - [5, 38, 7], axis=1)
    axis = rays[np.argmax(scores)]
    if edge[0] < 0:
        edge = -edge
    return head, axis, edge


def _hand(actor, bind, M, H, tracks, k, side, target):
    # Resolve the hand from the actual wrist after clamping unreachable targets.
    pole = [-1 if side == "Right" else 1, -1, -0.55]
    for (i, key), mat in arm_pose(
        actor, M, bind, H, side, target, np.array(pole)
    ).items():
        name = actor.nodes[i].name
        tracks[name, key][k] = Rotation.from_matrix(mat).as_quat()
    start = M[actor.names[side + "Arm"], :3, 3]

    def length(p, q):
        return np.linalg.norm(
            bind[actor.names[side + p], :3, 3] - bind[actor.names[side + q], :3, 3]
        )

    reach = length("Arm", "ForeArm") + length("ForeArm", "Hand") + 0.031 * H
    return start + unit(target - start) * min(reach, np.linalg.norm(target - start))


def _put(tracks, k, name, xyz, rotation):
    tracks[name, "translation"][k] = xyz
    tracks[name, "rotation"][k] = Rotation.from_matrix(rotation).as_quat()
    tracks[name, "scale"][k] = 1


@lru_cache(maxsize=1)
def _dimensions(actor, bank):
    bind = actor.transforms()
    H = np.ptp(actor.skin(bind)[:, 1])
    return bind, H, height(bank) / H


def _sword(bank, action, actor, tracks, bind, H, px):
    n = len(tracks["Sword", "scale"]) - 1
    drawing = action in ("TransitionRaisingSword", "TransitionLoweringSword")
    for k in range(n):
        M = actor.transforms({key: v[k] for key, v in tracks.items()})
        j = n - 1 - k if action == "TransitionLoweringSword" else k
        u = j / max(1, n - 1)
        if drawing and u < 0.8:
            # The fist stays on the hilt through the first half of the draw.
            belt = tracks["Scabbard", "translation"][k]
            axis = Rotation.from_quat(tracks["Scabbard", "rotation"][k]).as_matrix()[
                :, 1
            ]
            dist = 0.059 + max(0.0, (u - 0.4) / 0.4) * 0.36
            target = belt + axis * dist * H
            grip = _hand(actor, bind, M, H, tracks, k, "Right", target)
            direction = unit(belt - grip)
            _put(tracks, k, "Sword", grip, align([0, 1, 0], direction))
            continue
        row = blade(bank, action, k)
        if row is None or row[6] < 6.2 or not 9 < row[7] < 25:
            continue
        base, tip = row[:3], row[3:6]
        axis = unit(tip - base)
        target = (base - 4 * axis) / px
        grip = _hand(actor, bind, M, H, tracks, k, "Right", target)
        # Preserve the measured direction and compensate for limited reach.
        aim = unit(0.7 * axis + 0.3 * unit(tip / px - grip))
        _put(tracks, k, "Sword", grip, align([0, 1, 0], aim))


def _scatlock(bank, action, actor, tracks, bind, H, px):
    n = len(tracks["Axe", "scale"]) - 1
    # The second glove is on the haft. There is no separate shield.
    if ("Shield", "scale") in tracks:
        tracks["Shield", "scale"][:] = 0
    for k in range(n):
        if not tracks["Axe", "scale"][k].any():
            continue
        result = _axe(bank, action, k)
        if result is None:
            continue
        head, axis, edge = result
        M = actor.transforms({key: v[k] for key, v in tracks.items()})
        r = _hand(actor, bind, M, H, tracks, k, "Right", (head - axis * 11) / px)
        l = _hand(actor, bind, M, H, tracks, k, "Left", (head - axis * 26) / px)
        if np.linalg.norm(r - l) > 0.04:
            axis = unit(0.5 * axis + 0.5 * unit(r - l))
        edge = unit(edge - axis * (edge @ axis))
        _put(
            tracks,
            k,
            "Axe",
            (r + l) * 0.5 + axis * 0.05 * H,
            np.stack([edge, axis, np.cross(edge, axis)], 1),
        )


def _flail(bank, action, k):
    idx = _catalog()[bank]["actions"][action]["id"]
    maps = np.zeros((16, 256, 256), "f")
    for d, fr in enumerate(embedded_frames(ASSETS, bank, idx)):
        x, y, _ = fr[k]
        rgba, m = load((ASSETS, bank, idx, d, k, x, y))
        rgb = rgba[:, :, :3].astype("f")
        silver = ((rgb.mean(2) > 55) & (np.ptp(rgb, axis=2) < 53) & m).astype("f")
        cov = uniform_filter(m.astype("f"), 9, mode="constant")
        score = uniform_filter(silver, 3, mode="constant") * np.clip(
            1 - cov * 1.6, 0, 1
        )
        h, w = m.shape
        xx, yy = int(x) + 128, int(y) + 128
        if xx < 0 or yy < 0 or xx + w > 256 or yy + h > 256:
            return None, 0
        maps[d, yy : yy + h, xx : xx + w] = score
    # Use silhouette to reject non-isolated torso.
    best = np.array([0, 60, 0])
    for st in [3, 0.65]:
        if st == 3:
            q = np.indices((39, 27, 39)).reshape(3, -1).T * 3.0 - [57, 39, 57]
            q = q[np.linalg.norm(q[:, [0, 2]], axis=1) > 15]
        else:
            q = np.indices((7, 7, 7)).reshape(3, -1).T * 0.65 - 1.95
        pts = q + best
        ij = np.floor(pts @ P.transpose(0, 2, 1) + 128).astype(int).clip(0, 255)
        score = maximum_filter(maps, size=(1, 3, 3)) if st == 3 else maps
        support = score[np.arange(16)[:, None], ij[:, :, 1], ij[:, :, 0]].sum(0)
        best = pts[np.argmax(support)]
    return best, support.max()


def _knight(bank, action, actor, tracks):
    # The ball is a skinned part attached to the end of the chain. Rotate
    # joints only, so the handle stays seated in the rider's palm.
    _, _, px = _dimensions(actor, bank)
    n = len(tracks["Handle", "rotation"]) - 1
    for k in range(n):
        point, evidence = _flail(bank, action, k)
        if evidence < 2.1:
            continue
        M = actor.transforms({key: v[k] for key, v in tracks.items()})
        grip = M[actor.names["Handle"], :3, 3]
        target = point / px
        if np.linalg.norm(target - grip) < 0.12:
            continue
        arm = M[actor.names["RightArm"], :3, 3]
        hand = M[actor.names["RightHand"], :3, :3]
        shaft = np.linalg.norm(tracks["Chain", "translation"][k])
        chain = 0.22
        if np.linalg.norm(target - grip) > shaft + chain:
            turn = align(grip - arm, target - arm)
            shoulder = M[actor.names["RightShoulder"], :3, :3]
            tracks["RightArm", "rotation"][k] = Rotation.from_matrix(
                shoulder.T @ turn @ M[actor.names["RightArm"], :3, :3]
            ).as_quat()
            grip = arm + turn @ (grip - arm)
            hand = turn @ hand
        axis = unit(target - grip)
        reach = min(np.linalg.norm(target - grip), shaft + chain)
        forward = (reach**2 + shaft**2 - chain**2) / (2 * reach)
        # With slack, allow the flail head to hang below the handle.
        pole = np.array([0.0, 1.0, 0.0])
        if abs(axis[1]) > 0.99:
            pole = np.array([-1.0, 0.0, 0.0])
        up = unit(pole - axis * (axis @ pole))
        link = axis * forward + up * np.sqrt(max(0.0, shaft**2 - forward**2))
        handle = align([0, 0, 1], link)
        tracks["Handle", "rotation"][k] = Rotation.from_matrix(
            hand.T @ handle
        ).as_quat()
        tracks["Chain", "rotation"][k] = Rotation.from_matrix(
            handle.T @ align([0, 0, 1], target - grip - link)
        ).as_quat()


def _stay_mounted(action, actor, tracks):
    # In nonfatal hit, recovery and tied sprites the rider remains in the
    # saddle. Retain the horse trajectory and adjust only the rider subtree.
    ref = "WaitingSword" if action.endswith("Sword") else "WaitingUpright"
    clip = next(c for c in actor.a.animations if c.name == ref)
    rider = set()

    def descend(i):
        rider.add(actor.nodes[i].name)
        for j in actor.nodes[i].children:
            descend(j)

    descend(actor.names["Hips"])
    n = len(tracks["Hips", "translation"]) - 1
    for channel in clip.channels:
        name = actor.nodes[channel.target.node].name
        if name in rider:
            values = actor.get(clip.samplers[channel.sampler].output)
            tracks[name, channel.target.path][:n] = values[0]
    t = np.linspace(0, 1, n)
    if action.startswith("FallingBack"):
        bend = -0.42 * t - 0.24 * np.sin(np.pi * t)
    elif action.startswith("StandingUp"):
        bend = -0.42 * (1 - t)
    elif action.startswith("BeingUnconscious"):
        bend = np.full(n, -0.42)
    elif action in ("WakingUp", "BeingTied"):
        bend = np.full(n, -0.26)
    else:
        bend = 0.12 * np.sin(2 * np.pi * t)
    spine = tracks["Spine02", "rotation"]
    spine[:n] = (
        Rotation.from_euler("x", bend[:, None]) * Rotation.from_quat(spine[:n])
    ).as_quat()
    for k in range(n):
        M = actor.transforms({key: v[k] for key, v in tracks.items()})
        barrel = M[actor.names["Barrel"]]
        hand = barrel[:3, :3].T @ (M[actor.names["LeftHand"], :3, 3] - barrel[:3, 3])
        for side in (-1, 1):
            # Preserve the muzzle attachment and sag while moving the free
            # end of each rein from the saddle to the left glove.
            delta = hand - tracks[f"Rein{side}_5", "translation"][k]
            for i in range(1, 6):
                tracks[f"Rein{side}_{i}", "translation"][k] += i / 5 * delta


def repair(bank, action, actor, tracks):
    if bank.startswith("Knight") and action.startswith(
        (
            "FallingBack",
            "BeingUnconscious",
            "StandingUp",
            "Rolling",
            "WakingUp",
            "FallingInHole",
            "BeingTied",
        )
    ):
        _stay_mounted(action, actor, tracks)
    elif bank.startswith("Knight") and action.startswith(
        ("Parrying", "Striking", "Executing", "Menacing", "Provoking")
    ):
        _knight(bank, action, actor, tracks)
    elif bank == "Scatlock" and ("Axe", "scale") in tracks:
        _scatlock(bank, action, actor, tracks, *_dimensions(actor, bank))
    elif (
        bank in ("Sherif", "sherif", "Guisbourne", "Longchamp")
        and ("Sword", "scale") in tracks
        and any(
            tag in action for tag in ("Sword", "Smalltalk", "Menacing", "Provoking")
        )
    ):
        _sword(bank, action, actor, tracks, *_dimensions(actor, bank))
