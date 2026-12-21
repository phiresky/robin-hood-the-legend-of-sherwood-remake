"""Fit a Meshy humanoid to a moving saddle. Y is up, +Z forward, +X rider left.

All lengths are expressed in horse withers heights. Each pose maps a joint
name to its world position and a rotation relative to its world bind frame.
Bind coordinates are centered on Hips. For skinning, transform vertex v by
R @ (v - joints[name]) + position, then blend with the original weights.
"""

from math import cos, pi, sin, sqrt, tau

import numpy as np
from scipy.spatial.transform import Rotation
from skin import Actor


def _unit(v):
    length = np.linalg.norm(v)
    if length < 1e-8:
        raise ValueError("Degenerate limb in rider skeleton")
    return v / length


def _aim(v, w):
    """Shortest rotation aligning one bone to a target without axial roll."""
    a, b = _unit(v), _unit(w)
    axis = np.cross(a, b)
    if a @ b < -0.999999:
        return Rotation.from_rotvec(
            pi * _unit(np.cross(a, np.eye(3)[np.argmin(abs(a))]))
        ).as_matrix()
    return Rotation.from_quat([*axis, 1 + a @ b]).as_matrix()


def _rot(pitch=0, yaw=0, roll=0):
    return Rotation.from_euler("xyz", [pitch, yaw, roll]).as_matrix()


def _smooth(v):
    u = min(1.0, max(0.0, v))
    return u * u * (3 - 2 * u)


def _fall(action, u):
    if action.startswith(("Dying", "FallingBack", "FallingInHole")):
        return _smooth((u - 0.29) / 0.71)
    if action.startswith(("StandingUp", "WakingUp")):
        return 1 - _smooth(u / 0.84)
    return float(
        action.startswith(("BeingDead", "BeingUnconscious", "BeingTied", "Rolling"))
    )


class Rider:
    def __init__(self, path, height=1.12):
        self.actor = m = Actor(str(path))
        names = [m.nodes[j].name for j in m.ids]
        if len(set(names)) != len(names):
            raise ValueError("Duplicate rider bone names")
        scale = height / np.ptp(m.v[:, 1])
        bind = m.transforms()
        origin = bind[m.names["Hips"], :3, 3]
        self.vertices = (m.v - origin) * scale
        self.joints = {
            name: (bind[j, :3, 3] - origin) * scale
            for j, name in zip(m.ids, names, strict=True)
        }
        self.indices, self.weights = m.j, m.w
        self.parents = {"Hips": None}
        for j in m.ids:
            for child in m.nodes[j].children:
                if child in m.ids:
                    self.parents[m.nodes[child].name] = m.nodes[j].name
        if self.parents.keys() != self.joints.keys():
            raise ValueError("Expected connected Meshy skeleton rooted at Hips")
        self._order = []

        def visit(j):
            self._order.append(m.nodes[j].name)
            for child in m.nodes[j].children:
                if child in m.ids:
                    visit(child)

        visit(m.names["Hips"])
        self._grips = {}
        for side in ("Left", "Right"):
            key = side + "Hand"
            weight = ((m.j == names.index(key)) * m.w).sum(axis=1)
            self._grips[side] = (
                np.average(self.vertices, axis=0, weights=weight**2) - self.joints[key]
            )
        # Supporting points for a prone rider. Include extreme vertices of
        # each rigid region so the boots and pauldrons don't sink on contact.
        winners = m.j[np.arange(len(m.j)), np.argmax(m.w, axis=1)]
        directions = np.array(
            [[x, y, z] for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1)]
        )
        self._support = {}
        for i in np.unique(winners):
            pts = self.vertices[winners == i] - self.joints[names[i]]
            self._support[names[i]] = pts[np.argmax(pts @ directions.T, axis=0)]

    def grip(self, pose, side):
        """Center of the gloved fist for attaching a weapon or reins."""
        hand, R = pose[side + "Hand"]
        return hand + R @ self._grips[side]

    def _arm(self, side, rotation, goal, pole):
        """Two-link IK with the elbow biased outward and below the wrist."""
        arm, elbow, hand = [side + part for part in ("Arm", "ForeArm", "Hand")]
        upper = self.joints[elbow] - self.joints[arm]
        lower = self.joints[hand] - self.joints[elbow]
        a, b = np.linalg.norm(upper), np.linalg.norm(lower)
        reach = np.clip(np.linalg.norm(goal), abs(a - b) + 0.002, a + b - 0.002)
        along = (a * a + reach * reach - b * b) / (2 * reach)
        axis = _unit(goal)
        bend = _unit(pole - axis * (axis @ pole))
        fore = axis * along + bend * sqrt(max(0, a * a - along * along))
        rotation[arm] = _aim(upper, fore)
        rotation[elbow] = rotation[hand] = _aim(lower, reach * axis - fore)

    def pose(self, action, phase, progress, seat, tilt, bounce):
        """Sample a clip. Phase cycles [0,1), progress ends at 1 for one-shots.

        Seat is the saddle surface. Positive tilt is a rear in radians. Bounce
        is the horse's current vertical excursion, already included in seat.
        """
        run = "Running" in action or "Charging" in action
        walk = any(s in action for s in ("Walking", "Strafing", "Turning"))
        drive = float(run or walk)
        if action.startswith("Transition") and drive and "Charging" not in action:
            drive = (
                _smooth(progress)
                if action.endswith(
                    (
                        "RunningUpright",
                        "RunningAlerted",
                        "WalkingUpright",
                        "WalkingAlerted",
                    )
                )
                else 1 - _smooth(progress)
            )
        drop = _fall(action, progress)
        wave = tau * phase * (2 if run else 1)
        pulse = sin(pi * progress)
        strike = action.startswith(("Striking", "Executing"))
        arc = sin(pi * _smooth(progress))
        parry = float(action.startswith(("Parrying", "Menacing", "Provoking")))
        if action.startswith("Transition"):
            if action.endswith(("ParryingSword", "Menacing")):
                parry = _smooth(progress)
            if action.endswith("WaitingSword"):
                parry = 1 - _smooth(progress)
        sign = 1 if "Left" in action else -1
        yaw = sign * 0.53 * sin(tau * progress) * pulse if strike else 0
        # Helmet center measured against the caparison in 16 views of
        # Knight03. The 32-frame run repeats every 16 frames. The first
        # two harmonics retain the nod without quantized pixel jitter.
        if run:
            forward = (
                2.108 * sin(wave)
                - 2.759 * cos(wave)
                - 0.287 * sin(2 * wave)
                + 0.5 * cos(2 * wave)
            )
            heave = (
                0.364 * sin(wave)
                - 0.417 * cos(wave)
                + 0.136 * sin(2 * wave)
                - 0.077 * cos(2 * wave)
            )
        else:
            forward = -0.487 * cos(wave) + 0.522 * sin(2 * wave) - 0.166 * cos(2 * wave)
            heave = 0.288 * sin(2 * wave) - 0.494 * cos(2 * wave)
        # 48 pixels per withers height and about 0.25 units effective
        # shoulder lever between the seated pelvis and helmet.
        lean = 0.064 + ((0.117 if run else 0.046) + forward / 12.0) * drive
        lean += 0.018 * cos(wave) + 0.38 * bounce
        if strike:
            lean += 0.27 * arc
        if "Bored" in action:
            lean += 0.12
        if "Extracting" in action:
            lean += 0.36 * pulse
        if "Hit" in action or "Stunned" in action:
            lean -= 0.49 * pulse
        if "Dying" in action or "FallingBack" in action:
            lean -= 0.47 * pulse
        look = sign * 0.83 * pulse if "Looking" in action else 0
        lean *= 1 - drop
        pitch = -tilt * (1 - drop)
        # Pelvis follows the saddle. The chest stays closer to vertical when
        # the horse rears and the heels stay down through the stride.
        saddle = _rot(pitch)
        rise = drive * ((0.036 if run else 0.009) + heave / 48) - 0.14 * bounce
        hips = seat + saddle @ np.array(
            [0.008 * drive * sin(wave), 0.098 + rise, -0.012]
        )
        hips = hips * (1 - drop) + drop * np.array([-0.64, 0.13, -0.02])
        hips[1] += 0.31 * sin(pi * drop)
        root = _rot(-0.5 * pi * drop, 0.74 * drop, 0.34 * sin(pi * drop))
        rotation = {"Hips": saddle}
        for bone, f in (("Spine02", 0.5), ("Spine01", 0.8), ("Spine", 1)):
            rotation[bone] = _rot(pitch * (1 - 0.94 * f) + lean * f, yaw * f)
        rotation["neck"] = _rot(lean * 0.42, yaw * 0.78 + 0.35 * look)
        rotation["Head"] = _rot(0.032 + lean * 0.19, yaw * 0.45 + look)
        for side, s in (("Left", 1), ("Right", -1)):
            rotation[side + "Shoulder"] = rotation["Spine"]
            for start, end, goal in [
                (
                    "UpLeg",
                    "Leg",
                    [
                        s * (0.169 - 0.115 * drop),
                        -0.11 + drop * (-0.09) - rise,
                        0.159 * (1 - drop),
                    ],
                ),
                ("Leg", "Foot", [s * 0.028, -0.22, -0.076 + 0.067 * drop]),
            ]:
                key = side + start
                rotation[key] = saddle @ _aim(
                    self.joints[side + end] - self.joints[key], goal
                )
            rotation[side + "Foot"] = _rot(pitch * 0.63, -s * 0.01 + s * 0.31 * drop)
            # Targets are shoulder-relative. The rein hand absorbs the motion
            # of the neck while the weapon hand has its own swing and guard.
            goal = np.array([-0.066, -0.153 - 0.6 * bounce, 0.196 - 0.04 * drive])
            if s < 0:
                goal = np.array([-0.046, -0.175, 0.166])
                if strike:
                    high = 0.21 if "Low" in action or "Down" in action else 0.29
                    goal += arc * np.array(
                        [
                            sign * 0.18 * cos(progress * pi),
                            high * cos(progress * pi) + 0.14,
                            0.176,
                        ]
                    )
                elif parry:
                    goal += parry * np.array(
                        [0.04, 0.084 if "Low" in action else 0.205, 0.078]
                    )
                elif "Sword" in action:
                    guard = 1.0
                    if "Raising" in action:
                        guard = _smooth(progress)
                    if "Lowering" in action:
                        guard = 1 - _smooth(progress)
                    goal += guard * np.array([-0.041, 0.061, 0.041])
            goal = (1 - drop) * goal + drop * np.array([s * 0.22, -0.14, 0.035])
            self._arm(side, rotation, goal, np.array([s * 0.63, -1.0, -0.66]))
        result = {}
        for key in self._order:
            parent = self.parents[key]
            if parent is None:
                pos, R = hips, root @ rotation[key]
            else:
                p, r = result[parent]
                pos = p + r @ (self.joints[key] - self.joints[parent])
                R = root @ rotation[key] if key in rotation else r
            result[key] = (pos, R)
        if drop:
            floor = min(
                result[j][0][1] + (points @ result[j][1][1]).min()
                for j, points in self._support.items()
            )
            for p, _ in result.values():
                p[1] -= floor if drop == 1 else min(0.0, floor)
        return result
