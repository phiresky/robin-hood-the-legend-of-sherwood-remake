"""Fit cant, grip, and the back-to-hand path for campaign archers.

Run this module as a script to rebuild repair_ranged.json from CastViewer.
The measurements are in sprite pixels, followed by a rotation vector (radians)
and the fit score. Each authored skin shares its family's weapon trajectories.
"""

import base64
import io
import json
from functools import cache, partial
from hashlib import sha256
from pathlib import Path

import numpy as np
from armfit import align, arm_pose
from fidelity import embedded_frames
from PIL import Image
from scipy.ndimage import distance_transform_edt, gaussian_filter
from scipy.spatial.transform import Rotation as Rot

ROOT = Path(__file__).resolve().parents[3] / "output/cast"
v = ROOT / "CastViewer/assets"
DATA = Path(__file__).with_suffix(".json")


def src(b, i, d, k):
    _name, e = list(r[b]["actions"].items())[i]
    x, y, data = embedded_frames(v, b, e["id"])[d][k]
    return Image.open(io.BytesIO(base64.b64decode(data))).convert("RGBA"), x, y


A = (8 - np.arange(16)) * np.pi / 8
C, S = np.cos(A), np.sin(A)
P = np.stack(
    [np.c_[C, C * 0, S], np.c_[-0.545 * S, C * 0 - 0.839, 0.545 * C]], axis=1
).reshape(32, 3)


def field(b, i, k):
    """Reward thin foreground and penalize misses in every camera."""
    a = np.zeros((16, 128, 128), bool)
    for d in range(16):
        im, x, y = src(b, i, d, k)
        v = np.array(im)
        mask = (v[:, :, 3] > 0) & ~(
            (v[:, :, 0] == 0) & ((v[:, :, 1] == 251) | (v[:, :, 2] == 255))
        )
        x, y = int(x + 64), int(y + 86)
        a[d, y : y + im.height, x : x + im.width] = mask
    near = np.stack([distance_transform_edt(~mask) for mask in a])
    far = np.stack([distance_transform_edt(mask) for mask in a])
    thin = gaussian_filter(a.astype(float), [0, 2, 2])
    score = (
        (1 - thin) ** 2 * 4 * np.exp(-0.6 * near**2)
        - np.minimum(near * 0.22, 3)
        - np.minimum(far * 0.1, 0.5)
    )
    return gaussian_filter(score, [0, 0.6, 0.6]).astype("f")


def projection(X):
    p = (X @ P.T).reshape(-1, 16, 2)
    return np.clip(p + [64, 86], 0, 127).astype(np.int32)


def values(X, F):
    p = projection(X)
    return F[np.arange(16), p[:, :, 1], p[:, :, 0]].mean(1)


def unit(x):
    return x / np.linalg.norm(x)


def basis(y, z):
    y = unit(np.array(y))
    x = unit(np.cross(y, z))
    return np.stack((x, y, np.cross(x, y)), axis=1)


def seed(b, i, name, k, n):
    if (
        i in range(15, 28)
        or i in range(61, 71)
        or i in range(81, 100)
        or "Climbing" in name
        or "Falling" in name
        or "Waking" in name
        or "Being" in name
        or "Sitting" in name
    ):
        return
    p, y, z = [10, 28, 2], [-0.5, 0.4, 1], [0, -1, 0.3]
    if (
        b.startswith("Archer")
        and i < 10
        or b.startswith("Archer")
        and name in ("LookingLeft", "LookingRight", "Special", "Weeping")
    ):
        p, y, z = [2, 37, -9], [0.58, 1, 0.1], [0, 0, -1]
    if i in range(10, 15):
        p, y, z = [7, 30, 10], [0, 0.7, 1], [0, -1, 0.4]
    if i in range(28, 61):
        p, y, z = [0, 36, 17], [1, -0.15, -0.4], [0, 0.9, 0.6]
    if i in (71, 72, 73, 74):
        p, y, z = [-3, 31, 17], [-1, 0.5, 0], [0, -1, 0.3]
    if 75 <= i <= 80 or "BowLeaning" in name:
        p, y, z = [-2, 43, 26], [0, 1, 0], [0, 0, 1]
    if "Leaning" in name and "Bow" not in name:
        p, y, z = [5, 37, 11], [0, 0.5, 1], [0, 1, 0]
    return np.r_[p, Rot.from_matrix(basis(y, z)).as_rotvec()]


def fit(F, prior, last, rng, dynamic):
    """Fit the curved limb to all 16 views, narrowing perturbations each pass."""
    t = np.linspace(-1.0, 1.0, 15)
    coords = np.stack((t * 0, t * 20, -7 * t * t), axis=1)

    def fitness(X):
        R = Rot.from_rotvec(X[:, 3:]).as_matrix()
        Xs = coords @ R.transpose(0, 2, 1) + X[:, None, :3]
        score = values(Xs.reshape(-1, 3), F).reshape(len(X), -1).mean(1)
        score -= np.linalg.norm(X[:, :3] - prior[:3], axis=1) * (
            0.006 if dynamic else 0.014
        )
        score -= np.linalg.norm(X[:, :3] - last[:3], axis=1) * (
            0.004 if dynamic else 0.009
        )
        axes = R[:, :, 2]
        score += (
            axes
            @ Rot.from_rotvec(last[3:]).as_matrix()[:, 2]
            * (0.04 if dynamic else 0.09)
        )
        return score

    X = np.stack((prior, last))
    for s in [1, 0.62, 0.4, 0.24, 0.14, 0.08, 0.04]:
        m = X[rng.integers(len(X), size=200)]
        pert = rng.standard_normal(m.shape) * [6, 6, 6, 0.72, 0.72, 0.72] * s
        m[:, :3] += pert[:, :3]
        m[:, 3:] = (
            Rot.from_rotvec(pert[:, 3:]) * Rot.from_rotvec(m[:, 3:])
        ).as_rotvec()
        X = np.r_[X, m]
        val = fitness(X)
        ii = np.argsort(-val)[:16]
        X = X[ii]
    return X[0], val[ii[0]]


def run(b):
    rng = np.random.default_rng(42)
    cache = {}
    out = {}
    for i, (name, e) in enumerate(r[b]["actions"].items()):
        n = e["poses"]
        last = None
        for k in range(n):
            prior = seed(b, i, name, k, n)
            if prior is None:
                continue
            key = sha256(
                str([row[k] for row in embedded_frames(v, b, e["id"])]).encode()
            ).digest()
            if key not in cache:
                F = field(b, i, k)
                cache[key] = fit(
                    F,
                    prior,
                    prior if last is None else last,
                    rng,
                    i in range(28, 81) or "Transition" in name,
                )
            x, conf = cache[key]
            last = x
            out.setdefault(name, []).append(np.r_[x, conf].round(4).tolist())
    return out


if __name__ == "__main__":
    r = json.loads((ROOT / "work/roster.json").read_text())
    DATA.write_text(
        json.dumps(
            {b: run(b) for b in ("Archer03", "MerryManBow")}, separators=(",", ":")
        )
        + "\n"
    )


@cache
def _fits():
    return json.loads(DATA.read_text())


def _arm(actor, tracks, M, bind, H, k, side, target, raised=False):
    shoulder = actor.names[side + "Arm"]
    elbow = actor.names[side + "ForeArm"]
    hand = actor.names[side + "Hand"]
    origin = M[shoulder, :3, 3]
    reach = (
        np.linalg.norm(M[elbow, :3, 3] - origin)
        + np.linalg.norm(M[hand, :3, 3] - M[elbow, :3, 3])
        + 0.031 * H
    )
    delta = target - origin
    if np.linalg.norm(delta) > reach:
        target = origin + reach * unit(delta)
    pole = np.array(
        [0.56 if side == "Left" else -0.56, 0.28 if raised else -1.0, -0.68]
    )
    for (j, key), matrix in arm_pose(actor, M, bind, H, side, target, pole).items():
        name = actor.nodes[j].name
        if (name, key) in tracks:
            tracks[name, key][k] = Rot.from_matrix(matrix).as_quat()
    return target


def _put(tracks, k, name, p, R):
    tracks[name, "translation"][k] = p
    tracks[name, "rotation"][k] = Rot.from_matrix(R).as_quat()


def _bow(tracks, k, H, p, R, draw):
    _put(tracks, k, "Bow", p, R)
    center = p - 0.129 * H * R[:, 2] if draw is None else draw
    for sign, key in ((1, "Upper string"), (-1, "Lower string")):
        end = p + H * (sign * 0.356 * R[:, 1] - 0.129 * R[:, 2])
        _put(tracks, k, key, end, align([0, 1, 0], center - end))
        tracks[key, "scale"][k, 1] = np.linalg.norm(center - end) / H
    if draw is not None and ("Arrow", "scale") in tracks:
        _put(tracks, k, "Arrow", draw, align([0, 1, 0], p - draw))
        tracks["Arrow", "scale"][k, 1] = np.linalg.norm(p - draw) / H + 0.061


# Source frames at the start of alert, in sprite pixels. His left hand
# goes over the shoulder before the bow swings free of the quiver.
_DRAW = [
    ([1, 41, -10], [0.6, 0.8, -0.2], [-0.3, 0, -0.9], [8, 30, 3]),
    ([1, 42, -9], [0.6, 0.8, 0], [-0.3, 0, -1], [9, 30, 3]),
    ([1, 43, -9], [0.6, 0.8, 0], [-0.3, 0, -1], [10, 32, 4]),
    ([1, 42, -9], [0.6, 0.8, 0], [-0.3, 0, -1], [12, 39, 4]),
    ([2, 43, -8], [0.6, 0.8, 0], [-0.3, 0, -1], [12, 52, 1]),
    ([3, 44, -7], [0.6, 0.8, 0.1], [0, 0.1, -1], [11, 53, -5]),
    ([4, 45, -6], [0.6, 0.8, 0.3], [0.4, 0.1, -1], [10, 52, -4]),
    ([3, 46, 3], [0.7, 0.6, 0.5], [1, -0.6, -0.6], [9, 51, 7]),
    ([0, 40, 17], [0.8, -0.6, 0], [0, 0, 1], [6, 35, 17]),
    ([8, 24, 5], [0.45, -0.3, -1], [0.3, -1, 0.4], [8, 24, 5]),
]


def _draw_index(name, k):
    if name == "TransitionWaitingUprightWaitingAlerted":
        return k
    if name.startswith("TransitionWaitingAlertedWaitingUpright"):
        return max(0, 9 - k)
    if (
        name
        in (
            "TransitionWaitingUprightRunningUpright",
            "TransitionWalkingUprightRunningUpright",
        )
        and k < 2
    ):
        return k + 7
    if name == "TransitionRunningUprightWaitingUpright" and k >= 6:
        return [8, 7, 5, 4, 0][k - 6]
    if name == "TransitionRunningUprightWalkingUpright" and k >= 2:
        return [7, 5, 4, 0][k - 2]


def _cross(action, k, n):
    # Stock angle measured in the side view. The stirrup reaches the
    # ground and stays there through the middle of the cocking sequence.
    if action == "TransitionUnloadBow":
        return _cross("TransitionLoadingBow", (15, 13, 11, 12, 11, 10, 3, 1, 0)[k], 16)
    if (
        action.startswith(
            (
                "WaitingUpright",
                "TransitionWaitingUprightBored",
                "TransitionWaitingUprightWaitingUprightBored",
                "Turning",
                "Looking",
                "WalkingUpright",
                "WalkingStairs",
                "RunningUpright",
            )
        )
        and "Alerted" not in action
    ):
        return [1, 33, 12], -15, 26
    if action == "TransitionLoadingBow":
        pitch = [
            -25,
            -48,
            -72,
            -84,
            -87,
            -87,
            -87,
            -87,
            -86,
            -80,
            -49,
            -26,
            -20,
            -14,
            -9,
            0,
        ][k]
        height = [28, 23, 20, 19, 19, 19, 19, 19, 19, 19, 24, 30, 31, 32, 35, 40][k]
        return [0 if k < 10 else -4, height, 12 if k < 10 else 14], pitch, 0
    if action.startswith(
        (
            "AimingWithBow",
            "ShootingWithBow",
            "TransitionRaisingBow",
            "TransitionLoweringBow",
            "TransitionEquipBow",
            "TransitionUnequipBow",
        )
    ):
        low = "Leaning" in action
        pitch = -14 if low else 0
        height = 36 if low else 40
        if "Shooting" in action and k == n - 1:
            height = 34
        if "Equip" in action or "Unequip" in action:
            height = 34
        return [-7, height, 14], pitch, 0
    if action == "LeaningOut":
        return [-13, 25, 5], -50, -85
    if (
        "Parrying" in action
        and "Transition" not in action
        and "Smalltalk" not in action
    ):
        return [-3, 36, 14], 46, 0
    if action.startswith(
        (
            "WaitingSword",
            "Strafing",
            "WaitingAlerted",
            "WalkingAlerted",
            "WalkingStairsAlerted",
            "TurningAlerted",
            "LookingRightAlerted",
            "LookingLeftAlerted",
        )
    ):
        return [-6, 34, 14], 0, 0


def _stance(actor, tracks, M, k, pitch):
    """Turn the shooting stance toward the target and bend over the stock."""
    turn = Rot.from_euler("y", 52, degrees=True).as_matrix()
    lean = Rot.from_euler("x", max(0, -pitch - 12) * 0.52, degrees=True).as_matrix()
    root = M[actor.names["Armature"], :3, :3]
    for joint, delta in (("Hips", turn), ("Spine02", turn.T @ lean)):
        key = joint, "rotation"
        if key not in tracks:
            raise ValueError(f"Missing rotation for {joint}")
        parent = root if joint == "Hips" else M[actor.names["Hips"], :3, :3]
        q = Rot.from_quat(tracks[key][k]).as_matrix()
        tracks[key][k] = Rot.from_matrix(
            np.linalg.solve(parent, delta @ parent @ q)
        ).as_quat()
    return actor.transforms({a: v[k] for a, v in tracks.items()})


def repair(bank, action, actor, tracks):
    cross = bank.startswith("Crossbowman")
    key = "Crossbow" if cross else "Bow"
    if (key, "rotation") not in tracks:
        return
    n = len(tracks[key, "rotation"]) - 1
    family = "MerryManBow" if bank == "MerryManBow" else "Archer03"
    rows = _fits()[family].get(action)
    if not cross and rows is None:
        return
    H = 1.76 if cross else 1.71 if family == "MerryManBow" else 1.78
    bind = actor.transforms()
    last = None
    for k in range(n):
        if not tracks[key, "scale"][k].any():
            continue
        M = actor.transforms({a: v[k] for a, v in tracks.items()})

        if cross:
            state = _cross(action, k, n)
            if not state:
                continue
            center, pitch, yaw = state
            if "Bow" in action and "Equip" not in action and "Unequip" not in action:
                M = _stance(actor, tracks, M, k, pitch)
        arm = partial(_arm, actor, tracks, M, bind, H, k)
        if cross:
            R = Rot.from_euler("YX", [yaw, -pitch], degrees=True).as_matrix()
            p = np.array(center) / 32
            down = 0.028 * H * R[:, 1]
            if action == "LeaningOut":
                p = arm("Right", p - down) + down
            else:
                # Under the forestock and behind the trigger.
                front = 0.095 * H * R[:, 2]
                rear = -0.083 * H * R[:, 2]
                if action == "TransitionLoadingBow" and 2 <= k <= 9:
                    front = R[:, 2] * np.interp(
                        k, [2, 4, 8, 9], [0.02, 0.08, -0.14, -0.12]
                    )
                    rear = -0.24 * R[:, 2]
                p = arm("Left", p + front - down) - front + down
                arm("Right", p + rear - down)
            _put(tracks, k, key, p, R)
            continue
        x = np.array(rows[k])
        p = x[:3] / 32
        R = Rot.from_rotvec(x[3:6]).as_matrix()
        draw = None
        i = _draw_index(action, k) if family == "Archer03" else None
        melee = any(
            w in action for w in ("Sword", "Smalltalk", "Menacing", "Provoking")
        )
        if i is not None:
            pos, y, z, left = _DRAW[i]
            p = np.array(pos) / 32
            R = basis(y, z)
            # Keep the palm on the curved limb while pulling clear of the head.
            if 5 <= i <= 8:
                along = (0.33, 0.30, 0.26, 0.17)[i - 5]
                limb = (
                    along * R[:, 1] - 0.129 * H * (along / (0.356 * H)) ** 2 * R[:, 2]
                )
                p = arm("Left", p + limb, i < 8) - limb
            else:
                arm("Left", np.array(left) / 32, i == 4)
            right = M[actor.names["Hips"], :3, 3] + [
                -0.205,
                -0.12 * min(1.0, i / 5),
                0.1,
            ]
            arm("Right", right)
        elif family == "Archer03" and x[2] < -4 and not melee:
            # Back slung. Do not have the hand follow the bow.
            if action.startswith(
                (
                    "WaitingUpright",
                    "TransitionWaitingUprightBored",
                    "TransitionWaitingUprightWaitingUprightBored",
                )
            ):
                for side, sign in (("Left", 1), ("Right", -1)):
                    palm = M[actor.names["Hips"], :3, 3] + [0.205 * sign, 0, 0.098]
                    arm(side, palm)
        elif x[6] < 0.32 or x[1] < 17:
            continue
        elif melee:
            if R[0, 1] < 0:
                R = R @ np.diag([-1, -1, 1])
            spacing = 0.105 * H
            offset = R[:, 1] * spacing
            p = arm("Left", p + offset) - offset
            arm("Right", p - offset)
        else:
            if ("Arrow", "scale") in tracks and tracks["Arrow", "scale"][k].any():
                # The string often scores as strongly as the upper limb. Resolve
                # ambiguities using the known aim direction and string hand.
                if (
                    "Leaning" not in action
                    and (
                        "Aiming" in action
                        or "Shooting" in action
                        or "Raising" in action
                        or "Lowering" in action
                        or ("Loading" in action and k == n - 1)
                        or ("Unload" in action and k == 0)
                    )
                    and p[1] < 1.25
                ):
                    p = np.array([-0.09, 1.37, 0.86])
                    R = np.eye(3)
                draw = tracks["Arrow", "translation"][k].copy()
            p = arm("Left", p)
        # A symmetric limb has two equivalent solutions. Preserve tip identity.
        if last is not None and last[:, 1] @ R[:, 1] < 0:
            R = R @ np.diag([-1, -1, 1])
        last = R
        _bow(tracks, k, H, p, R, draw)
