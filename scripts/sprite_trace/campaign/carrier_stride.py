"""Plant a carrier's boots under a moving pelvis and a steady shoulder."""

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.spatial.transform import Rotation

from guard_restore_ik import exp, transpose, turn, unit
from leg_posture import orientation, relocate
from skin import skin_frames, skin_rows
from stock_playback import world_matrices

SIDES = ("Left", "Right")
ROOT = ("Hips", "translation")


def smooth_cycle(values, sigma):
    """Filter a whole period without counting the closing sample twice."""
    filtered = gaussian_filter1d(values[:-1], sigma, axis=0, mode="wrap")
    return np.concatenate((filtered, filtered[:1]))


def soften(tracks, joints, sigma, weight=1.0):
    """Use angular displacements so alternating quaternion signs cancel."""
    for name in joints:
        key = name, "rotation"
        q = Rotation.from_quat(tracks[key])
        delta = (q[0].inv() * q).as_rotvec()
        filtered = delta + weight * (smooth_cycle(delta, sigma) - delta)
        tracks[key] = (q[0] * Rotation.from_rotvec(filtered)).as_quat()


def stride_targets(samples, count, sigma):
    """Turn triangulated boot patches into support and swing trajectories."""
    raw = np.asarray(samples, float)
    if raw.shape != (count, 6) or not np.isfinite(raw).all():
        raise ValueError("Expected two measured boot centers for every walking pose")
    # Use the lower boot as the local floor. Broad patches on a swinging
    # toe sit a little higher than the lowest point on the moving sole.
    centers = raw.reshape(-1, 2, 3)
    target = smooth_cycle(np.concatenate([centers, centers[:1]]), sigma)
    y = target[:, :, 1]
    rise = np.maximum(0.0, y - y.min(axis=1, keepdims=True) - 0.12)
    y[:] = 0.04 + 0.82 * rise**2 / (rise + 0.20)
    return target


def reachable(leg, shift):
    """Ease out horizontal travel near full extension, leaving room to bend."""
    hip = leg[:, 0]
    ankle = leg[:, 2] + shift
    reach = np.linalg.norm(np.diff(leg, axis=1), axis=2).sum(1) - 0.42
    delta = ankle - hip
    if np.any(np.abs(delta[:, 1]) >= reach):
        raise ValueError("The boot target is below the available leg reach")
    limit = np.sqrt(reach**2 - delta[:, 1] ** 2)
    xz = delta[:, [0, 2]]
    radius = np.linalg.norm(xz, axis=1)
    reduction = 1.3 * np.logaddexp(0.0, (radius - limit) / 1.3)
    result = shift.copy()
    result[:, [0, 2]] -= unit(xz) * np.minimum(radius, reduction)[:, None]
    return result


class Stride:
    def __init__(self, actor, px):
        self.actor = actor
        self.px = px
        dominant = np.asarray(actor.ids)[
            actor.j[np.arange(len(actor.j)), actor.w.argmax(1)]
        ]
        self.rows = []
        for side in SIDES:
            nodes = [actor.names[side + part] for part in ("Foot", "ToeBase")]
            boots = np.flatnonzero(np.isin(dominant, nodes))
            if not len(boots):
                raise ValueError(f"No {side} boot vertices")
            self.rows.append(skin_rows(actor, boots))

    def soles(self, world):
        """Measure the center of the tread, including a raised heel or toe."""
        centers = []
        for rows in self.rows:
            skin = np.stack(list(skin_frames(self.actor, world, self.px, rows)))
            height = skin[:, :, 1].min(1)
            w = np.exp(-(((skin[:, :, 1] - height[:, None]) / 2.1) ** 2))
            center = (w[:, :, None] * skin).sum(1) / w.sum(1)[:, None]
            center[:, 1] = height
            centers.append(center)
        return np.stack(centers, axis=1)

    def adjust(self, tracks, world, shift, *, limit=False):
        for i, side in enumerate(SIDES):
            joints = [side + part for part in ("UpLeg", "Leg", "Foot")]
            ids = [self.actor.names[k] for k in ["Hips", *joints]]
            basis = orientation(world[:, ids])
            leg = world[:, ids[1:]][:, :, :3, 3] * self.px
            delta = shift[:, i]
            if limit:
                delta = reachable(leg, delta)
            hip, knee, foot = np.moveaxis(leg, 1, 0)
            thigh, shin, _, _ = relocate(
                hip, knee, foot, basis[:, 1], basis[:, 2], foot + delta
            )
            joint = np.stack([basis[:, 0], thigh, shin, basis[:, 3]], axis=1)
            for k, name in enumerate(joints):
                local = transpose(joint[:, k]) @ joint[:, k + 1]
                tracks[name, "rotation"] = Rotation.from_matrix(local).as_quat()

    def plant(self, tracks, offsets, rest):
        """Use the loaded standing pose as the anchor through pickup and release."""
        world = world_matrices(self.actor, tracks)
        feet = [self.actor.names[side + "Foot"] for side in SIDES]
        ankles = world[:, feet][:, :, :3, 3] * self.px
        shift = offsets + ankles[rest] - ankles
        height = self.soles(world[rest : rest + 1])[0, :, 1]
        shift[:, :, 1] += 0.016 - height
        self.adjust(tracks, world, shift)
        for side, idx in zip(SIDES, feet, strict=True):
            toe = tracks[side + "ToeBase", "rotation"]
            toe[:] = toe[rest].copy()
            foot = side + "Foot", "rotation"
            basis = orientation(world[:, idx])
            angle = transpose(basis) @ basis[rest]
            q = Rotation.from_quat(tracks[foot]) * Rotation.from_matrix(angle)
            tracks[foot] = q.as_quat()

    def support(self, tracks, world, hold):
        """Match the loaded shoulder in world space without changing bone lengths."""
        names = self.actor.names
        mid, upper, top = (names[k] for k in ("Spine02", "Spine01", "Spine"))
        center = hold[top, :3, 3] * self.px
        start = world[:, mid, :3, 3] * self.px
        link = world[:, top, :3, 3] * self.px - start
        # The lower back moves with the hips. Solve its vertical position
        # from the link length, leaving the measured bend in the middle.
        target = center - start
        vertical = np.square(link).sum(1) - np.square(target[:, [0, 2]]).sum(1)
        if np.any(vertical <= 0):
            raise ValueError("Loaded shoulder is beyond the carrier's reach")
        target[:, 1] = np.sqrt(vertical)
        rise = center[1] - start[:, 1] - target[:, 1]
        tracks[ROOT][:, 1] += 100 * rise / self.px
        swing = exp(turn(unit(link), unit(target)))
        pelvis = orientation(world[:, names["Hips"]])
        low = transpose(pelvis) @ swing @ orientation(world[:, mid])
        high = transpose(swing @ orientation(world[:, upper])) @ orientation(hold[top])
        tracks["Spine02", "rotation"] = Rotation.from_matrix(low).as_quat()
        tracks["Spine", "rotation"] = Rotation.from_matrix(high).as_quat()
        # Counter the pelvis displacement at both ankles before steering
        # each boot to the position measured on its own walking frame.
        y = self.soles(world)[:, :, 1]
        correction = np.zeros((*y.shape, 3))
        correction[:, :, 1] = -rise[:, None] - np.minimum(y, 0.0)
        self.adjust(tracks, world, correction)

    def ground(self, tracks, height):
        """Recover contact lost to smoothing and calf weights on the boots."""
        for _ in range(2):
            world = world_matrices(self.actor, tracks)
            shift = np.zeros((*height.shape, 3))
            shift[:, :, 1] = height - self.soles(world)[:, :, 1]
            self.adjust(tracks, world, shift)

    def walk(self, tracks, hold, samples, sigma):
        soften(tracks, ("Hips", "Spine02", "Spine01"), 0.93)
        tracks[ROOT] = smooth_cycle(tracks[ROOT], 0.93)
        world = world_matrices(self.actor, tracks)
        self.support(tracks, world, hold)
        target = stride_targets(samples, len(world) - 1, sigma)
        world = world_matrices(self.actor, tracks)
        shift = (target - self.soles(world)) * [0.975, 1.0, 0.99]
        self.adjust(tracks, world, shift, limit=True)
        legs = [side + part for side in SIDES for part in ("UpLeg", "Leg", "Foot")]
        soften(tracks, legs, 1.0, 0.83)
        self.ground(tracks, target[:, :, 1])
