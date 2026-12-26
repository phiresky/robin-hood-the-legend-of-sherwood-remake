"""Trace narrow blades from the 16 original directions and fit soldier grips.

The campaign palette swaps share animation timing and geometry. Measure the
03 bank for each family once, then solve reach on each actual skeleton.
"""

import base64
import io
import json
from functools import cache
from pathlib import Path

import numpy as np
import scipy.ndimage as nd
from armfit import align, arm_pose, unit
from batches import height
from fidelity import embedded_frames
from PIL import Image
from scipy.spatial.transform import Rotation as R

ROOT = Path(__file__).resolve().parents[3] / "output" / "cast"
VIEWER = ROOT / "CastViewer/assets"


def field(who, action_id, k):
    mask = np.zeros((16, 110, 122), dtype="f")
    images = embedded_frames(VIEWER, who, action_id)
    for d, row in enumerate(images[:16]):
        x, y, encoded = row[k]
        im = np.asarray(
            Image.open(io.BytesIO(base64.b64decode(encoded))).convert("RGBA")
        )
        code = im.view("<u4").reshape(im.shape[:2])
        fg = (code != 0xFF00FB00) & (code != 0xFFFF0000) & (im[:, :, 3] > 0)
        yy, xx = np.nonzero(fg)
        xx += round(61 + x)
        yy += round(80 + y)
        keep = (xx >= 0) & (xx < 122) & (yy >= 0) & (yy < 110)
        mask[d, yy[keep], xx[keep]] = 1
    # Favour thin, isolated foreground pixels. A little blur tolerates the
    # quantization of a one-pixel blade in the source.
    density = nd.uniform_filter(mask, (1, 9, 9))
    thin = mask * np.maximum(0, 0.63 - density)
    return [
        nd.gaussian_filter(x, (0, 0.85, 0.85)) for x in (thin * 3 + mask * 0.05, mask)
    ]


ds = (8 - np.arange(16)) * np.pi / 8
proj = np.stack(
    [
        np.c_[np.cos(ds), ds * 0, np.sin(ds)],
        np.c_[-0.545 * np.sin(ds), ds * 0 - 0.839, 0.545 * np.cos(ds)],
    ],
    axis=1,
)


def sample(P, fs):
    x, y = (P @ proj.reshape(-1, 3).T).reshape(len(P), 16, 2).transpose(2, 0, 1)
    x = (x + 61).astype(int).clip(0, 121)
    y = (y + 80).astype(int).clip(0, 109)
    return [f[np.arange(16), y, x].mean(1) for f in fs]


grid = np.mgrid[-60:60:2, -10:96:2, -60:60:2].reshape(3, -1).T


def solve(who, i, k):
    # Carve a coarse volume with the four cardinal views. Score the
    # remaining candidates against all sixteen original projections.
    fs = field(who, i, k)
    p = grid
    for j in [0, 4, 8, 12]:
        x, y = (p @ proj[j].T).T
        p = p[
            fs[1][
                j, (y + 80).astype(int).clip(0, 109), (x + 61).astype(int).clip(0, 121)
            ]
            > 0.012
        ]
    a, b = sample(p, fs)
    score = a * b.clip(0, 0.42) * (p[:, 1] > 7)
    ind = np.argsort(score)[-40:]
    return p[ind], score[ind], fs


def line(who, i, k):
    p, s, fs = solve(who, i, k)
    L = 25 if " A" in who else 35
    # Vote for a line using every candidate pair separated by at least
    # seven pixels. Refit its inliers by weighted principal component.
    diff = p[:, None] - p
    leng = np.linalg.norm(diff, axis=-1)
    a, b = np.nonzero(np.triu(leng >= 7))
    if not len(a) or s.max() < 0.03:
        return None
    unit = diff[a, b] / leng[a, b, None]
    dis = (diff[a] ** 2).sum(2) - ((diff[a] * unit[:, None]).sum(2)) ** 2
    score = (np.exp(-dis / 4) * s**2).sum(1)
    g = np.argmax(score)
    w = np.exp(-dis[g] / 5) * s**2
    center = np.average(p, axis=0, weights=w)
    t = np.linalg.eigh((p - center).T @ ((p - center) * w[:, None]))[1][:, -1]
    if t @ (center - [0, 36, 0]) < 0:
        t = -t
    # Refine the weighted inlier axis on successively finer local grids.
    for step in (1.0, 0.4):
        offsets = np.indices((5, 5, 5)).reshape(3, -1).T - 2
        x = np.arange(-L, L + 1, 2)
        positions = center + x[None, :, None] * t + offsets[:, None, :] * step
        a, _ = sample(positions.reshape(-1, 3), fs)
        a = a.reshape(len(offsets), -1)
        ns = np.exp(-(np.linalg.norm(offsets, axis=1)[:, None] ** 2) * 0.18)
        w = ns * a**3
        center = np.average(positions.reshape(-1, 3), axis=0, weights=w.ravel())
        pts = positions.reshape(-1, 3) - center
        u = np.linalg.eigh(pts.T @ (pts * w.ravel()[:, None]))[1][:, -1]
        t = u * np.sign(t @ u)
    x = np.arange(-L - 8, L + 8)
    a, b = sample(center + x[:, None] * t, fs)

    # Slide the visible length of the blade along the fitted line. Bias
    # its outer endpoint towards the last occupied pixel before open air.
    visible = L - 4
    evidence = a + 0.04 * np.minimum(b, 0.45) - 0.15 * np.maximum(0.3 - b, 0)
    scores = np.convolve(evidence, np.ones(visible), mode="valid")
    start = np.argmax(scores - 0.16 * b[visible - 1 :])
    q = scores[start]
    z = x[start + visible - 1]
    tip = center + t * (z + 1)
    return np.r_[tip - t * L, t, q]


@cache
def catalog():
    path = ROOT / "work/roster.json"
    return json.loads((path if path.exists() else ROOT / "roster.json").read_bytes())


# Source-pixel hilt paths for frames with the blade hidden by the shield.
# The draw crosses the torso before clearing the scabbard. Sheathing
# reverses that path without repeating the first rest frame.
DRAW = [
    (6, 34, 5, 0.11, -0.74, -0.72),
    (6, 34, 5, 0.11, -0.74, -0.72),
    (6, 35, 6, 0.11, -0.74, -0.72),
    (6, 38, 10, 0.11, -0.74, -0.72),
    (5, 43, 15, 0.11, -0.74, -0.72),
    (0, 49, 21, 0.31, -0.64, -0.71),
    (-6, 37, 24, 0.8, 0.6, 0.1),
    (-10, 29, 19, 0.18, 0.76, 0.63),
]
CHARGE = [DRAW[0], DRAW[2], DRAW[4], (-3, 48, 14, -0.85, -0.37, -0.31)]
PARRY = (-14, 26, 6, 0.08, 0.72, 0.69)


@cache
def trace(family, action):
    bank = family + "03"
    entry = catalog()[bank]["actions"][action]
    a = family == "Soldier A"
    i = entry["id"]
    result = []
    for k in range(entry["poses"]):
        if a and i in (52, 53):
            result.append(DRAW[k if i == 52 else 7 - k])
            continue
        if a and i == 156 and k < 4:
            result.append(CHARGE[k])
            continue
        if a and (i == 77 or (i == 76 and k == 2) or (i == 79 and k == 0)):
            result.append(PARRY)
            continue
        fit = line(bank, i, k)
        if fit is None or fit[6] < (7.7 if a else 11):
            result.append(None)
            continue
        if not a and i == 75 and k == 8:
            # At the apex the blade runs down the back, almost exactly
            # through the reference point used to orient the line.
            fit[:3] += 35 * fit[3:6]
            fit[3:6] *= -1
        result.append(fit[:6])
    # Interpolate short gaps due to occlusion, never extrapolate from
    # unrelated poses or fill long gaps.
    for k, row in enumerate(result):
        if row is not None:
            continue
        end = next(
            (j for j in range(k + 1, len(result)) if result[j] is not None), None
        )
        if k and end is not None and end - k <= 2 and result[k - 1] is not None:
            v = np.asarray(result[k - 1])
            result[k] = v + (np.asarray(result[end]) - v) / (end - k + 1)
    return result


def kick(actor, tracks, M, k):
    # Soldier B's straight attack is a front kick while holding the blade
    # upright. Flex hip and knee independently through chamber and return.
    thigh, shin, foot = [actor.names["Right" + s] for s in ("UpLeg", "Leg", "Foot")]
    hip = actor.names["Hips"]
    t = np.deg2rad([0, 47, 83, 98, 98, 98, 83, 47, 0][k])
    bend = np.deg2rad([0, 77, 92, 27, 19, 27, 92, 77, 0][k])
    ref = M[hip, :3, :3]
    for joint, child, angle in [
        (thigh, shin, t),
        (shin, foot, t - bend),
    ]:
        direction = [0, -np.cos(angle), np.sin(angle)]
        r = align(M[child, :3, 3] - M[joint, :3, 3], direction) @ M[joint, :3, :3]
        tracks[actor.nodes[joint].name, "rotation"][k] = R.from_matrix(
            np.linalg.solve(ref, r)
        ).as_quat()
        ref = r


def brace(m, tracks, M, k, row, H, bind):
    """Lean into reaching thrusts and bring the shield around the left elbow."""
    # The source guard is side-on. The wide sword lunge turns the
    # right shoulder forwards and carries the shield away from the blade.
    z = row[2]
    extend = np.clip((z - 18) / 13, 0, 1)
    if extend > 0:
        shoulder = M[m.names["RightArm"], :3, 3]
        other = M[m.names["LeftArm"], :3, 3]
        yaw = np.arctan2(shoulder[2] - other[2], other[0] - shoulder[0])
        delta = R.from_euler(
            "yx", [(np.deg2rad(63) - yaw) * extend, 0.46 * extend]
        ).as_matrix()
        hip = M[m.names["Hips"], :3, :3]
        spine = M[m.names["Spine02"], :3, :3]
        tracks["Spine02", "rotation"][k] = R.from_matrix(
            np.linalg.solve(hip, delta @ spine)
        ).as_quat()
        neck = M[m.names["neck"], :3, :3]
        upper = M[m.names["Spine"], :3, :3]
        tracks["neck", "rotation"][k] = R.from_matrix(
            np.linalg.solve(delta @ upper, neck)
        ).as_quat()
        M = m.transforms({key: v[k] for key, v in tracks.items()})
        # The shield arm lowers as the sword arm extends. Keep the elbow
        # tucked to avoid lifting the shield above the head with the torso.
        palm = M[m.names["LeftHand"], :3, 3]
        target = M[m.names["Hips"], :3, 3] + H * np.array([0.18, 0.108, 0.122])
        for (index, path), r in arm_pose(
            m,
            M,
            bind,
            H,
            "Left",
            palm + extend * (target - palm),
            np.array([0.6, -0.85, -0.55]),
        ).items():
            tracks[m.nodes[index].name, path][k] = R.from_matrix(r).as_quat()
        M = m.transforms({key: v[k] for key, v in tracks.items()})
    return M


def repair(bank, action, actor, tracks):
    family = bank[:-2]
    if family not in ("Soldier A", "Soldier B") or ("Sword", "scale") not in tracks:
        return
    two = family == "Soldier B"
    i = catalog()[bank]["actions"][action]["id"]
    combat = 52 <= i <= 79 or i in (
        96,
        100,
        101,
        102,
        103,
        104,
        110,
        152,
        153,
        154,
        156,
    )
    if not combat and not (
        two
        and (
            34 <= i <= 40
            or 227 <= i <= 232
            or i in (122, 123, 164, 155, 169, 189, 207, 208, 209)
        )
    ):
        return
    rows = trace(family, action)
    bind = actor.transforms()
    H = np.ptp(actor.v[:, 1])
    if not 1 < H < 3:
        H = np.ptp(actor.skin(bind)[:, 1])
    px = height(bank)
    hands = [("Right", -1), ("Left", 1)] if two else [("Right", -1)]
    for k, row in enumerate(rows):
        if row is None or not np.any(tracks["Sword", "scale"][k]):
            continue
        M = actor.transforms({key: v[k] for key, v in tracks.items()})
        if two and i == 67 and 0 < k < 8:
            kick(actor, tracks, M, k)
        if not two and i in (67, 68):
            M = brace(actor, tracks, M, k, row, H, bind)
        if (
            not two
            and ("Shield", "translation") in tracks
            and (52 <= i <= 75 or i in (96, 100, 156))
        ):
            # Relative to the forearm, the shield projects away from
            # the body with its point angled slightly downwards.
            wrist = M[actor.names["LeftHand"], :3, 3]
            elbow = M[actor.names["LeftForeArm"], :3, 3]
            reach = np.clip((row[2] - 18) / 13, 0, 1) if i in (67, 68) else 0
            yaw = 54 + 13 * reach
            tracks["Shield", "rotation"][k] = R.from_euler(
                "yxz", [yaw, -13, -12], degrees=True
            ).as_quat()
            tracks["Shield", "translation"][k] = (
                0.67 * wrist + 0.33 * elbow + H * np.array([0.036, -0.02, 0.024])
            )
        blade = unit(np.array(row[3:]))
        grip = np.array(row[:3]) * H / px
        if not two and (
            (i == 52 and k < 3) or (i == 53 and k >= 5) or (i == 156 and k < 2)
        ):
            sheath = R.from_quat(tracks["Scabbard", "rotation"][k]).as_matrix()[:, 1]
            blade = -sheath
            grip = tracks["Scabbard", "translation"][k] + 0.059 * H * sheath
        # Both palms must be reachable, even when the sprite torso leans
        # farther than the retargeted spine. Preserve blade angle throughout.
        offsets = {}
        for side, sign in hands:
            start, elbow, wrist = [
                actor.names[side + s] for s in ("Arm", "ForeArm", "Hand")
            ]
            reach = (
                sum(
                    np.linalg.norm(bind[a, :3, 3] - bind[b, :3, 3])
                    for a, b in [(start, elbow), (elbow, wrist)]
                )
                + 0.03 * H
            )
            offset = (
                H * sign * (0.041 * blade + np.array([0.012, 0, 0]))
                if two
                else np.zeros(3)
            )
            offsets[side] = offset
            pivot = M[start, :3, 3] - offset
            if np.linalg.norm(grip - pivot) > reach:
                grip = pivot + reach * unit(grip - pivot)
        for side, sign in hands:
            for (index, path), r in arm_pose(
                actor,
                M,
                bind,
                H,
                side,
                grip + offsets[side],
                np.array([sign * 0.54, -0.94, -0.44]),
            ).items():
                tracks[actor.nodes[index].name, path][k] = R.from_matrix(r).as_quat()
        tracks["Sword", "translation"][k] = grip
        tracks["Sword", "rotation"][k] = R.from_matrix(
            align([0, 1, 0], blade)
        ).as_quat()
        tracks["Sword", "scale"][k] = [
            1,
            35 / (px * 0.614) if two else 25 / (px * 0.46),
            1,
        ]
