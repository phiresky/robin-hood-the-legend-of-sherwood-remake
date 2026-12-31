"""Plant Robin's boots and keep his palms on a moving two-handed staff.

Translations are in game pixels before export. Angles are in degrees from
the bind pose except for the shaft, whose rotation starts in combat guard.
"""

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.spatial.transform import Rotation

from forest_flight import center_of_mass
from forest_grasp import project
from forest_pack import BOW
from forest_stance import Leg, knee_direction
from guard_restore_ik import apply, arm, corrections, transpose
from john_gait import JOINTS, SIDES, rotations
from leg_posture import orientation
from skin import skin_batch, skin_rows
from sprite_origin import NAME as ORIGIN
from stock_playback import world_matrices


def repeat(first, count):
    return {
        key: np.tile(row[0], (count, 1)).astype(float) for key, row in first.items()
    }


def upper(actor, first, px, origin, hips, staff, angles):
    """The sprite anchor follows the body without moving the feet."""
    tr = repeat(first, len(hips))
    tr[ORIGIN, "translation"] = origin / px
    tr["Hips", "translation"] = hips * (100 / px)
    tr["Staff", "translation"] = (staff[:, :3] + origin) / px
    key = "Staff", "rotation"
    tr[key] = (
        Rotation.from_rotvec(staff[:, 3:], degrees=True)
        * Rotation.from_quat(first[key][0])
    ).as_quat()
    for name in ("Hips", *JOINTS):
        row = rotations(actor, name, angles[name])
        if name.endswith("Hand"):
            # The hand node encodes the grip. Cancel that signal at the
            # physical wrist so its angle stays independent of the fingers.
            turn = Rotation.from_quat(first[name[:-4] + "Curl1", "rotation"][0])
            row = (Rotation.from_quat(row) * turn.inv()).as_quat()
        tr[name, "rotation"] = row
    return tr


def lock(actor, guard, tr, px, station):
    """Recover the contact axis of each closed palm from the standing guard."""
    world = world_matrices(actor, tr)
    pole = actor.names["Staff"]
    center = world[:, pole, :3, 3] * px
    direction = orientation(world[:, pole])[:, :, 1]
    ref = orientation(guard[0, pole])[:, 1]
    for j, side in enumerate(SIDES):
        _, joint, basis, _ = arm(actor, side, guard, px)
        links = apply(transpose(basis[:, :3]), np.diff(joint, axis=1))
        palm = tr[side + "Grasp", "translation"] * (px / 100)
        offset = np.empty((len(world), 4, 3))
        offset[:, :3] = links
        offset[:, 3] = palm
        axis = basis[0, -1].T @ ref
        nodes, xyz, active, _ = arm(actor, side, world, px)
        goal = center + station[:, j : j + 1] * direction - xyz[:, 0]
        fit = project(active, offset, axis, goal, direction, np.ones(len(world)))
        if np.max(np.abs(apply(fit, offset).sum(1) - goal)) > 1e-4:
            raise ValueError(f"{side} hand cannot reach the staff")
        for node, delta in corrections(nodes, active, fit):
            key = actor.nodes[node].name, "rotation"
            tr[key] = (
                Rotation.from_quat(tr[key]) * Rotation.from_rotvec(delta)
            ).as_quat()


class Stance:
    """Hold the leading foot flat and roll the rear boot on its skinned sole."""

    def __init__(self, actor, first, px):
        self.actor = actor
        self.first = first
        self.px = px
        self.bind = actor.transforms()
        self.guard = world_matrices(actor, repeat(first, 1))
        self.foot = {}
        self.ankle = {}
        for side in SIDES:
            node = actor.names[side + "Foot"]
            self.foot[side] = (
                orientation(self.guard[0, node]) @ orientation(self.bind[node]).T
            )
            self.ankle[side] = self.guard[0, node, :3, 3] * px
        self.roll = self.calibrate()

    def rear(self, tr, world, ankle, pitch, pole):
        """Bend the toes opposite the heel to keep the forefoot in contact."""
        tilt = Rotation.from_euler("x", pitch[:, None], degrees=True).as_matrix()
        leg = Leg(self.actor, self.bind, world, self.px, "Left")
        leg.place(tr, ankle, self.foot["Left"] @ tilt, pole)
        foot = orientation(self.bind[self.actor.names["LeftFoot"]])
        key = "LeftToeBase", "rotation"
        toe = Rotation.from_quat(self.first[key][0])
        bend = Rotation.from_euler(
            "x", -0.91 * np.minimum(26, pitch[:, None]), degrees=True
        )
        tr[key] = (
            Rotation.from_matrix(foot.T @ bend.as_matrix() @ foot) * toe
        ).as_quat()

    def calibrate(self):
        """Integrate contact patch travel at half-degree heel intervals."""
        a = self.actor
        pitch = np.arange(0, 47.5, 0.5)
        tr = repeat(self.first, len(pitch))
        ankle = np.tile(self.ankle["Left"], (len(pitch), 1))
        ids = [a.names["Left" + part] for part in ("UpLeg", "Leg", "Foot")]
        hip, knee, foot = self.guard[0, ids, :3, 3]
        pole = knee - foot - (hip - foot) * ((knee[1] - foot[1]) / (hip[1] - foot[1]))
        pole = np.tile(pole, (len(pitch), 1))
        dominant = np.asarray(a.ids)[a.j[np.arange(len(a.v)), np.argmax(a.w, axis=1)]]
        vertices = np.flatnonzero(np.isin(dominant, [ids[-1], a.names["LeftToeBase"]]))
        rows = skin_rows(a, vertices)
        world = world_matrices(a, tr)
        for _ in range(4):
            self.rear(tr, world, ankle, pitch, pole)
            world = world_matrices(a, tr)
            v = skin_batch(rows, world[:, a.ids] @ a.inv) * self.px
            height = v[:, :, 1].min(1)
            low = np.maximum(0, 1 - (v[:, :, 1] - height[:, None]) / 0.12) ** 2
            weight = low[:-1] + low[1:]
            drift = (
                np.sum(np.diff(v, axis=0) * weight[:, :, None], axis=1)
                / weight.sum(1)[:, None]
            )
            drift[:, 1] = 0
            ankle[1:] -= np.cumsum(drift, axis=0)
            ankle[:, 1] -= height
        return CubicSpline(pitch, ankle, extrapolate=False)

    def plant(self, tr, world, knees, pitch):
        if not np.all((0 <= pitch) & (pitch <= 47)):
            raise ValueError("Rear heel angle is outside the calibrated range")
        self.rear(tr, world, self.roll(pitch), pitch, knee_direction(knees[:, 0]))
        leg = Leg(self.actor, self.bind, world, self.px, "Right")
        leg.place(
            tr, self.ankle["Right"], self.foot["Right"], knee_direction(knees[:, 1])
        )

    def balance(self, tr, knees, pitch, route):
        """Translate the loose roots together and replant after each correction."""
        for _ in range(11):
            self.plant(tr, world_matrices(self.actor, tr), knees, pitch)
            world = world_matrices(self.actor, tr)
            residual = route - center_of_mass(self.actor, world) * self.px
            if np.max(np.abs(residual)) < 1e-6:
                return
            # The legs take part of each shift back as the feet replant.
            delta = residual * (1.155 / self.px)
            for name in ("Hips", ORIGIN, "Staff", *BOW):
                tr[name, "translation"] += delta * (100 if name == "Hips" else 1)
        raise ValueError("Cannot balance the staff action with both boots planted")
