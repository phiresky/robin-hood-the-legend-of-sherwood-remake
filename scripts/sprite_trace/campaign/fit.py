"""Fit a cyclic 22-pose walk to triangulated landmarks on the reference skeleton."""

import json
import os
from math import pi
from pathlib import Path

from scipy.interpolate import CubicSpline
from scipy.ndimage import gaussian_filter1d

from skin import Actor, Rot, np


def rotate(axis, d):
    return Rot.from_euler(axis, d, degrees=True).as_matrix()


def unit(v):
    return v / np.linalg.norm(v)


class ReferenceRig(Actor):
    def __init__(self, path):
        super().__init__(path)
        self.bind = self.transforms()
        self.body = self.skin(self.bind)
        self.height = np.ptp(self.body[:, 1])
        self.hip = self.names["Hips"]
        self.origin = self.bind[self.hip, :3, 3].copy()
        self.origin[1] = self.body[:, 1].min()


a = ReferenceRig(
    os.environ.get(
        "CAST_REFERENCE_RIG", "../intro-duel/robin-z-rigged_character_glb.glb"
    )
)
solution = Path(
    os.environ.get("CAST_WALK_SOLUTION", "../animation-study/walk/solution.json")
)
B = a.bind[:, :3, :3] * 100
bind = (a.bind[:, :3, 3] - a.origin) / a.height
J = a.names
s = json.loads(solution.read_text())["poses"]["WalkingUpright"]


def smooth(q, sigma=1.05):
    return gaussian_filter1d(q, sigma, axis=0, mode="wrap")


def trace(k):
    return smooth(
        np.array([s[str(i)][k]["fit"]["point"] for i in range(22)]) * [-1, 1, 1]
    )


def cyclic(x):
    return CubicSpline(np.arange(23), np.concatenate([x, x[:1]]), bc_type="periodic")


def delta(x):
    return x - x.mean(axis=0)


def norm(x):
    return np.linalg.norm(x)


def align(x, y):
    v = np.cross(unit(x), unit(y))
    return (
        Rot.from_rotvec(unit(v) * np.arctan2(norm(v), unit(x) @ unit(y))).as_matrix()
        if norm(v) > 1e-8
        else np.eye(3)
    )


tr = {k: cyclic(trace(k)) for k in s["0"] if k != "Tip"}
weight = cyclic(delta(trace("Pelvis") + trace("Head")) / 2)
feet = {}
sides = [("Left", 1, 11), ("Right", -1, 0)]
V0 = (a.body - a.origin) / a.height
for side, h, offset in sides:
    f = J[side + "Foot"]
    feet[side] = V0[(V0[:, 0] * h > 0) & (V0[:, 1] < 0.093)] - bind[f]


# Same stance timing for both sides. Fit the swing to the two traced strides.
def pair(k):
    return (np.roll(trace("Left " + k), -11, axis=0) + trace("Right " + k)) * 0.5


ankle = pair("Ankle")
toe = pair("Toe")
heel = (np.roll(trace("Heel L"), -11, axis=0) + trace("Heel R")) * 0.5
pitch = np.clip(
    np.degrees(
        np.arctan2(heel[:, 1] - toe[:, 1], np.maximum(toe[:, 2] - heel[:, 2], 5))
    ),
    -19,
    50,
)
pitch[8:14] = 0
pitch[14:17] *= [0.3, 0.65, 0.95]
pitch[2:6] *= [0.8, 1, 1, 1]
pitch = cyclic(smooth(pitch, 0.55))
# A 22-tick stride, with heel contact near tick 5 and toe-off near 18.
speed = 0.036
swing = (ankle[:, 2] - np.mean(ankle[:, 2])) / 54
z = speed * (10.7 - np.arange(22))
swing[5:17] = z[5:17]
swing[4] = z[5] + 0.009
swing[17] = z[16] - 0.015
swing[18] = swing[17] + 0.012
swing = cyclic(smooth(swing, 0.82))
lift = cyclic(
    np.array(
        [
            0.032,
            0.037,
            0.036,
            0.024,
            0.009,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0.002,
            0.009,
            0.017,
            0.024,
        ]
    )
)


def target(side, h, t):
    angle = 0.0 if 8 <= t <= 13 else pitch(t)
    F = rotate("y", h * 3) @ rotate("x", angle)
    foot = feet[side] @ F.T
    # Rotate around the grounded part of the boot rather than its ankle.
    leading = angle < 0
    pivot = feet[side][:, 2].min() * 0.76 if leading else feet[side][:, 2].max() * 0.86
    anchor = np.array([0, -feet[side][:, 1].min(), -pivot])
    correction = rotate("y", h * 3) @ (rotate("x", angle) @ anchor - anchor)
    z = (speed * (10.7 - t) if 8 <= t <= 13 else swing(t)) + correction[2]
    return F, np.array(
        [h * 0.048 + correction[0], -foot[:, 1].min() + max(0, lift(t)), z]
    )


def calc(t):
    t = t % 22
    p = {k: fn(t) for k, fn in tr.items()}
    R = np.tile(np.eye(3), (len(B), 1, 1))

    def twist(k):
        q = p["Left " + k] - p["Right " + k]
        return -np.rad2deg(np.arctan2(q[2], q[0]))

    hipturn = twist("Hip") * 0.36
    shoulderturn = twist("Shoulder") * 0.95
    sway = np.cos(t * pi / 11)
    R[a.hip] = rotate("y", hipturn) @ rotate("z", -1.6 * sway)
    for j, w in [
        ("Spine02", 0.35),
        ("Spine01", 0.7),
        ("Spine", 1.0),
        ("LeftShoulder", 1.0),
        ("RightShoulder", 1.0),
    ]:
        R[J[j]] = (
            rotate("y", hipturn * (1 - w) + shoulderturn * w)
            @ rotate("x", 4.5 + weight(t)[2] * 3)
            @ rotate("z", 1.7 * sway)
        )
    for j in ["neck", "Head", "head_end", "headfront"]:
        R[J[j]] = (
            rotate("y", shoulderturn * 0.29)
            @ rotate("x", 2 + weight(t)[2] * 3)
            @ rotate("z", 0.55 * sway)
        )
    root = np.array(
        [
            0.013 * sway + weight(t)[0] / 100,
            0.546 + weight(t)[1] * 0.031,
            weight(t)[2] / 80 - 0.003,
        ]
    )
    legs = []
    for side, h, shift in sides:
        i, j, k, toe_joint = [
            J[side + name] for name in ("UpLeg", "Leg", "Foot", "ToeBase")
        ]
        F, goal = target(side, h, (t - shift) % 22)
        R[k] = R[toe_joint] = F
        upper = bind[j] - bind[i]
        lower = bind[k] - bind[j]
        local = R[a.hip] @ (bind[i] - bind[a.hip])
        A = norm(upper)
        L = norm(lower)
        reach = np.sqrt(
            max(0, (A + L - 0.001) ** 2 - norm((root + local - goal)[[0, 2]]) ** 2)
        )
        cap = goal[1] + reach - local[1]
        root[1] = cap - np.logaddexp(0, (cap - root[1]) * 175) / 175
        legs.append((side, h, i, j, goal, local, upper, lower, A, L))
    for side, h, i, j, goal, local, upper, lower, A, L in legs:
        base = root + local
        axis = unit(goal - base)
        dist = norm(goal - base)
        pole = (p[side + " Knee"] - p[side + " Hip"]) / 54
        pole[0] = h * 0.025 + pole[0] * 0.15
        pole[2] += 0.085
        pole = unit(pole - axis * (pole @ axis))
        proj = (dist * dist + A * A - L * L) / (2 * dist)
        knee = base + axis * proj + pole * np.sqrt(max(0, A * A - proj * proj))
        R[i] = align(upper, knee - base)
        R[j] = align(lower, goal - knee)
        # Use shoulder, elbow and wrist observations, preserving both bone lengths.
        for b, c, u, v, sidegap in [
            ("Arm", "ForeArm", "Shoulder", "Elbow", 0.24),
            ("ForeArm", "Hand", "Elbow", "Wrist", -0.05),
        ]:
            x, y = J[side + b], J[side + c]
            vec = unit(p[side + " " + v] - p[side + " " + u])
            vec[0] = 0.4 * vec[0] + h * sidegap * 0.6
            if b == "ForeArm":
                vec[2] = max(0.085, vec[2])
            R[x] = align(bind[y] - bind[x], vec)
        R[J[side + "Hand"]] = R[J[side + "ForeArm"]]
    M = a.bind.copy()
    M[:, :3, :3] = R @ B * 0.01
    M[a.hip, :3, 3] = root * a.height + a.origin

    def visit(i):
        for j in a.nodes[i].children:
            M[j, :3, 3] = M[i, :3, 3] + M[i, :3, :3] @ a.nodes[j].translation
            visit(j)

    visit(a.hip)
    return M


def vertices(t):
    return (a.skin(calc(t)) - a.origin) / a.height


if __name__ == "__main__":
    for i in range(22):
        M = calc(i)
        P = (M[:, :3, 3] - a.origin) / a.height
        print(
            i,
            " ".join(
                str(np.round(P[J[k]][1:] * 100, 1))
                for k in ["Hips", "RightLeg", "RightFoot"]
            ),
            round(vertices(i)[:, 1].min(), 4),
        )
