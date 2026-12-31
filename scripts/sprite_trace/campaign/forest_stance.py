"""Plant Robin's boots while switching from his relaxed pose to archery.

Time is measured in poses along the shared path. Pose 0 is the standing
handoff, 9 is ready to load, 15 is level aim and 17 is high aim. The boots
turn on the ground around a fixed point before each transfer of weight.
"""

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.spatial.transform import Rotation

import leg_posture as leg
from forest_transfer import smooth
from guard_restore_ik import apply, exp, transpose, unit
from skin import skin_batch, skin_rows
from sprite_origin import NAME as ORIGIN
from stock_playback import world_matrices

# Rotation from bind to a level sole, and ankle height above that sole in pixels.
SOLES = {
    "Right": ([-0.07506191, 0.03181803, 0.01248317], 4.941439),
    "Left": ([-0.07317331, -0.17097335, -0.00690978], 5.239883),
}
KNEES = {
    "Right": [
        -11,
        -13,
        -13,
        -6,
        -7,
        -10,
        -47,
        -46,
        -76,
        -62,
        -74,
        -77,
        -74,
        -74,
        -58,
        -58,
        -56,
        -56,
    ],
    "Left": [
        12,
        23,
        27,
        30,
        28,
        24,
        -14,
        -21,
        -47,
        -62,
        -65,
        -64,
        -64,
        -64,
        -72,
        -68,
        -68,
        -67,
    ],
}


def floor(phase):
    # A moving sprite anchor and a stationary floor in the world coexist.
    return PchipInterpolator(
        [0, 1.05, 4.7, 6.25, 6.95, 7.5, 9, 10.15, 11, 17],
        [-0.78, -1.64, -1.66, -1.54, -1.17, -1.14, -0.74, -1.19, -1.22, -1.22],
    )(phase)


def pivot(start, stop, a, b, angles):
    """Infer the point under the boot that stays fixed as its yaw changes."""
    first, last = Rotation.from_euler("y", [[start], [stop]], degrees=True).as_matrix()
    rot = Rotation.from_euler("y", angles[:, None], degrees=True).as_matrix()
    x, z = np.linalg.solve((first - last)[[0, 2]][:, [0, 2]], np.subtract(b, a))
    delta = (first - rot) @ [x, 0.0, z]
    return (delta[:, [0, 2]] + a).T


def step(side, t):
    if side == "Left":
        u = smooth(t, 5.08, 6.96)
        swing = np.sin(u * np.pi)
        yaw = 5 - 36 * u - 14 * swing - 22 * smooth(t, 7.05, 7.95)
        tx, tz = pivot(-31, -53, [-2.73, 11.42], [-3.03, 11.12], yaw)
        x = (1 - u) * 3.58 + u * tx - 0.82 * swing
        z = (1 - u) * 4.91 + u * tz + swing
        lift, dip = 4.54, 28
    elif side == "Right":
        u = smooth(t, 7.05, 8.95)
        swing = np.sin(u * np.pi)
        turn = -17 - 39 * smooth(t, 5.1, 5.98)
        yaw = turn - 63 * u - 16.5 * swing
        tx, tz = pivot(-17, -56, [-5.89, -2.55], [-6.65, -2.71], turn)
        x = (1 - u) * tx + u * 2.61 - 0.2 * swing
        z = (1 - u) * tz - u * 9.75 + 0.2 * swing
        lift, dip = 1.95, 17
    else:
        raise ValueError(f"Unknown boot {side}")
    knee = PchipInterpolator(np.arange(18), KNEES[side])(t)
    return x, z, yaw, knee, lift * swing, np.deg2rad(dip) * swing


def swivel(angle, axis):
    return exp(np.asarray(angle)[:, None] * np.eye(3)[axis])


def knee_direction(degrees):
    angle = np.deg2rad(np.atleast_1d(degrees))
    return np.column_stack((np.sin(angle), 0 * angle, np.cos(angle)))


class Leg:
    """Place a rigid boot from an ankle, orientation and knee pole in world space."""

    def __init__(self, actor, bind, world, px, side):
        self.actor, self.px, self.side = actor, px, side
        root = actor.names["Hips"]
        self.joints = [actor.names[side + name] for name in ("UpLeg", "Leg", "Foot")]
        h, k, f = bind[self.joints, :3, 3] * px
        self.lengths = np.linalg.norm(h - k), np.linalg.norm(k - f)
        guide = unit(np.cross(h - k, k - f))
        guide *= np.sign(guide[0])
        if guide[0] < 0.85:
            guide = np.array([1.0, 0.0, 0.0])
        self.hi = leg.basis(guide, unit(h - k)).T
        self.lo = leg.basis(guide, unit(k - f)).T
        self.local = leg.orientation(bind[self.joints])
        self.root = leg.orientation(world[:, root])
        self.pelvis = self.root @ leg.orientation(bind[root]).T
        self.hip = world[:, self.joints[0], :3, 3] * px

    def place(self, tracks, ankle, foot, pole):
        """Two-link knee solve with twist distributed along thigh and shin."""
        ankle = np.broadcast_to(ankle, self.hip.shape)
        foot = np.broadcast_to(foot, self.root.shape)
        up = unit(self.hip - ankle)
        dist = np.linalg.norm(self.hip - ankle, axis=1)
        a, b = self.lengths
        if np.any((dist >= a + b) | (dist <= abs(a - b))):
            raise ValueError(f"Unreachable {self.side} boot target")
        along = (a * a + dist * dist - b * b) / (2 * dist)
        radius = np.sqrt(np.maximum(a * a - along * along, 0))
        axis = np.cross(up, pole)
        if np.any(np.linalg.norm(axis, axis=1) < 1e-8):
            raise ValueError(f"Ambiguous {self.side} knee direction")
        axis = unit(axis)
        knee = self.hip - up * along[:, None] + np.cross(axis, up) * radius[:, None]
        thigh, shin = unit(self.hip - knee), unit(knee - ankle)
        hi = leg.basis(axis, thigh) @ self.hi
        lo = leg.basis(axis, shin) @ self.lo
        first = leg.roll(self.pelvis, hi, thigh)
        last = leg.roll(foot, lo, shin)
        hi = leg.around(hi, thigh, 0.35 * first + 0.11 * last)
        lo = leg.around(lo, shin, 0.5 * last + 0.14 * first)
        parent = self.root
        for j, base, r in zip(self.joints, self.local, (hi, lo, foot), strict=True):
            current = r @ base
            q = Rotation.from_matrix(transpose(parent) @ current)
            tracks[self.actor.nodes[j].name, "rotation"] = q.as_quat()
            parent = current


class Boot(Leg):
    def __init__(self, actor, bind, world, px, side, phase, ground):
        super().__init__(actor, bind, world, px, side)
        x, z, yaw, knee, lift, self.dip = step(side, phase)
        tilt, height = SOLES[side]
        self.flat = Rotation.from_rotvec(tilt).as_matrix()
        self.yaw = swivel(np.deg2rad(yaw), 1)
        self.level = ground + lift
        self.ankle = np.column_stack((x, self.level + height, z))
        self.pole = knee_direction(knee)

    def solve(self, tracks, tilt, shift):
        foot = self.yaw @ swivel(tilt, 0) @ self.flat
        ankle = self.ankle.copy()
        ankle[:, 1] += shift
        self.place(tracks, ankle, foot, self.pole)

    def plate(self, bind):
        """Sample the heel and toe of the actual skinned boot."""
        actor = self.actor
        foot = self.joints[-1]
        ids = np.asarray(actor.ids)[actor.j]
        influence = (
            actor.w * np.isin(ids, [foot, actor.names[self.side + "ToeBase"]])
        ).sum(1)
        xyz = ((actor.v - bind[foot, :3, 3]) * self.px) @ self.flat.T
        sole = np.flatnonzero(
            (influence > 0.55) & (xyz[:, 1] < -SOLES[self.side][1] + 1.35)
        )
        along = xyz[sole, 2]
        regions = np.array([along < -0.5, along > 0.5])
        if not regions.any(axis=1).all():
            raise ValueError(f"{self.side} boot has no heel or toe samples")
        return skin_rows(actor, sole), along, regions

    def plant(self, tracks, bind):
        # The left heel blends with the shin. Level its skinned contact
        # points before adding the swing, preserving the original weights.
        angle = np.zeros(len(self.hip))
        shift = np.zeros_like(angle)
        if self.side == "Left":
            rows, along, regions = self.plate(bind)
            for _ in range(3):
                self.solve(tracks, angle, shift)
                w = world_matrices(self.actor, tracks)
                v = skin_batch(rows, w[:, self.actor.ids] @ self.actor.inv)
                dy = v[:, :, 1] * self.px - self.level[:, None]
                ids = np.where(regions[:, None], dy[None], np.inf).argmin(2)
                rear, front = dy[np.arange(len(w))[None], ids]
                heel, toe = along[ids]
                delta = (front - rear) / (toe - heel)
                shift += toe * delta - front
                angle += delta
        self.solve(tracks, angle + self.dip, shift)


def staff(tracks, px, phase, controls):
    """Keep the back-mounted staff clear during the turn and the high draw."""
    rows = np.asarray(controls)
    adjust = PchipInterpolator(rows[:, 0], rows[:, 1:])(phase)
    rotation = Rotation.from_quat(tracks["Staff", "rotation"]).as_matrix()
    swing = np.column_stack((adjust[:, 3], 0 * phase, adjust[:, 4])) / 36.0
    correction = exp(apply(rotation, swing))
    tracks["Staff", "rotation"] = Rotation.from_matrix(correction @ rotation).as_quat()
    tracks["Staff", "translation"] = tracks["Staff", "translation"] + adjust[:, :3] / px


def align(actor, tracks, px, phase, controls, *, staff_clock=None):
    if (ORIGIN, "translation") in tracks or np.any((phase < 0) | (phase > 17)):
        raise ValueError("Expected unregistered archery tracks on the shared path")
    base = floor(phase)
    bind = actor.transforms()
    world = world_matrices(actor, tracks)
    for side in SOLES:
        Boot(actor, bind, world, px, side, phase, base).plant(tracks, bind)
    staff(tracks, px, phase if staff_clock is None else staff_clock, controls)
    register(tracks, base, px)


def register(tracks, base, px, *, travel=None):
    """Level the floor and apply optional XZ travel in native pixels.

    The camera follows SpriteOrigin. The body and loose equipment move
    together in world space while each sprite keeps its original anchor.
    """
    if (ORIGIN, "translation") in tracks:
        raise ValueError("The clip already has a sprite origin")
    shift = np.column_stack((0 * base, -base, 0 * base)) / px
    if travel is not None:
        if np.shape(travel) != (len(base), 2) or not np.isfinite(travel).all():
            raise ValueError("Expected one finite XZ displacement per pose")
        shift[:, [0, 2]] = np.asarray(travel) / px
    tracks[ORIGIN, "translation"] = shift
    tracks["Hips", "translation"] = tracks["Hips", "translation"] + shift * 100.0
    for node in ("Bow", "Staff", "Top string", "Bottom string", "ExtractionArrow"):
        key = node, "translation"
        if key in tracks:
            tracks[key] = tracks[key] + shift
