"""Robin's leather coin pouch, positioned in the palm until release."""

import numpy as np
import trimesh
from scipy.spatial.transform import Rotation

from guard_restore_hand import palm_frame
from guard_restore_playback import read_tracks
from mendicant_props import append_mesh
from repair_cast import append_track, validate
from sprite_clock import game_keys
from stock_playback import world_matrices
from wrist_join import smoothstep

THROW = "ThrowingPurse"
PAY = "Paying"
GRIP_HEIGHT = 3.0


def pouch():
    """Build the gathered neck, rolled lip, body and drawstring in sprite units."""
    # Height, radius, depth of folds and ambient tint. The returning inner
    # edge of the lip encloses a dark recess at the top of the pouch.
    profile = [
        (-1.36, 0.40, 0.01, 0.46),
        (-1.25, 1.00, 0.025, 0.72),
        (-1.04, 1.32, 0.044, 0.89),
        (-0.69, 1.54, 0.065, 0.97),
        (-0.21, 1.57, 0.097, 1.0),
        (0.19, 1.41, 0.138, 1.05),
        (0.57, 1.07, 0.162, 1.04),
        (0.89, 0.79, 0.095, 0.85),
        (1.05, 0.64, 0.04, 0.62),
        (1.22, 0.64, 0.024, 0.72),
        (1.48, 0.68, 0.054, 0.92),
        (1.95, 0.71, 0.075, 1.04),
        (2.43, 0.705, 0.068, 0.95),
        (2.89, 0.71, 0.078, 0.99),
        (3.34, 0.74, 0.07, 1.12),
        (3.47, 0.72, 0.066, 1.35),
        (3.49, 0.62, 0.074, 1.12),
        (3.39, 0.565, 0.078, 0.59),
        (3.13, 0.53, 0.066, 0.32),
        (2.68, 0.37, 0.025, 0.19),
    ]
    n = 48
    t = np.arange(n) * 2 * np.pi / n
    vertices, colors, faces = [], [], []
    base = np.array([0.173, 0.067, 0.012])
    for j, (y, r, depth, tint) in enumerate(profile):
        fold = np.sin(7 * t + 0.45 * y + 0.4 * np.cos(3 * t)) + 0.20 * np.cos(
            11 * t + 0.8
        )
        radius = r + fold * depth
        height = y + 0.045 * np.cos(4 * t + 0.45) * min(1, abs(y - 1.1))
        vertices.extend(
            np.column_stack([radius * np.sin(t), height, 0.91 * radius * np.cos(t)])
        )
        colors.extend(base * tint * (1 + 0.18 * fold + 0.04 * np.cos(5 * t))[:, None])
        if j == 0:
            continue
        for i in range(n):
            a, b = (j - 1) * n + i, (j - 1) * n + (i + 1) % n
            faces.extend([(a, b, b + n), (a, b + n, a + n)])
    for j, (y, tint) in enumerate(((-1.37, 0.48), (2.46, 0.11))):
        center = len(vertices)
        vertices.append([0.0, y, 0.0])
        colors.append(base * tint)
        for i in range(n):
            a, b = i, (i + 1) % n
            offset = (len(profile) - 1) * n
            faces.append((center, b, a) if not j else (center, offset + a, offset + b))
    points = np.asarray(vertices)
    # Gather the neck into short uneven folds where it sits in the fingers.
    top = points[:, 1] > 1.48
    phi = np.arctan2(points[top, 0], points[top, 2])
    s = (points[top, 1] - 1.48) / (3.49 - 1.48)
    ripple = (
        0.08 * np.cos(4 * phi + 0.45)
        + 0.06 * np.cos(7 * phi)
        + 0.045 * np.sin(3 * phi + 0.92)
    )
    points[top, 1] = 1.48 + s * (2.62 - 1.48 + ripple)
    points[top, 0] *= 1.0 + 0.04 * np.sin(phi * 7) + 0.035 * s
    points[top, 2] *= 1.0 + 0.045 * np.sin(phi * 7) + 0.05 * s
    yield trimesh.Trimesh(points, faces, process=False), np.array(colors)
    for y in (1.05, 1.21):
        ring = trimesh.creation.torus(
            major_radius=0.67, minor_radius=0.084, major_sections=32, minor_sections=7
        )
        ring.apply_transform(
            trimesh.transformations.rotation_matrix(np.pi / 2, [1, 0, 0])
        )
        ring.apply_translation([0, y, 0])
        yield ring, [0.074, 0.025, 0.009]
    knot = trimesh.creation.icosphere(subdivisions=1)
    knot.apply_scale([0.17, 0.145, 0.12])
    knot.apply_translation([0, 1.13, 0.73])
    yield knot, [0.32, 0.15, 0.043]
    for sign in (-1, 1):
        previous = [0, 1.12, 0.76]
        for x, y, z in (
            (0.22, 0.84, 0.91),
            (0.42, 0.52, 1.17),
            (0.57, 0.15, 1.36),
            (0.65, -0.18, 1.43),
        ):
            end = [sign * x, y + 0.1 * sign, z]
            yield (
                trimesh.creation.cylinder(
                    radius=0.056, segment=[previous, end], sections=7
                ),
                [0.39, 0.202, 0.064],
            )
            previous = end


def palm(actor, world, fit, px):
    """Frame of the purse neck in front of the right palm."""
    bind = actor.transforms()
    hand = actor.names["RightHand"]
    joint = actor.names["RightCurl1"]
    axes = palm_frame("Right")
    pole = bind[hand, :3, 3] + axes @ fit["pole"] * 0.01
    m = world[:, joint] @ np.linalg.inv(bind[joint])
    neck = (m[:, :3, :3] @ pole + m[:, :3, 3]) * px
    basis = m[:, :3, :3] @ axes
    orientation = basis[:, :, [0, 2, 1]] * [1, 1, -1]
    return neck - GRIP_HEIGHT * orientation[:, :, 1], orientation


def trajectory(name, phase, center, rotation):
    """Transfer the purse from the grip to the throw or the recipient."""
    held = np.flatnonzero(phase == 3)
    if len(held) != 1:
        raise ValueError(f"{name} requires the held pose at key 3")
    k = held[0]
    if name == PAY:
        # The next sprite shows the pouch below the open hand. Ease the lip
        # past the fingertips before following the measured arc downwards.
        t = np.clip(phase - 3.0, 0.0, 1.75)
        flight = center[k] + t[:, None] * ([-0.12, 25.68, 23.28] - center[k])
        flight[:, 1] += 4.31 * t * (1.0 - t)
        center += (flight - center) * smoothstep(t / 0.64)[:, None]

        axis = rotation[k, :, 1]
        swing = np.cross(axis, [0.0, 1.0, 0.0])
        if axis[1] <= 0:
            raise ValueError("Purse neck faces down at release")
        # A vertical pouch is already upright and needs no rotation.
        length = np.linalg.norm(swing)
        if length > 1e-8:
            swing *= np.arctan2(length, axis[1]) / length
        roll = smoothstep((t[k:] - 0.05) / 0.91)
        rotation[k:] = (
            Rotation.from_rotvec(roll[:, None] * swing).as_matrix() @ rotation[k]
        )
        slip = np.sin(np.pi * np.minimum(t, 1.0)) ** 2
        center += (rotation[:, :, 0] * 0.23 + rotation[:, :, 2] * 0.19) * slip[:, None]
        last = 5.0
    elif name == THROW:
        # The projectile is separate after release. The last visible native
        # key with the pouch in the hand is the underarm wind-up.
        t = np.clip((phase - 3.5) * 2.0, 0.0, 1.0)
        release = center[k] + t[:, None] * [-4.4, 1.0, 7.3]
        center += (release - center) * smoothstep(t)[:, None]
        last = 4.0
    else:
        raise ValueError(f"Unknown purse motion {name}")
    shown = (phase >= 1.8) & (phase < last)
    return center, rotation, shown


def attach(actor, doc, binary, fit, px):
    clips = {c["name"]: c for c in doc["animations"]}
    if "Purse" in actor.names or not {PAY, THROW} <= clips.keys():
        raise ValueError("Both unequipped purse gestures are required")
    node = append_mesh(doc, binary, "Purse", pouch(), px)
    doc["nodes"][node]["scale"] = [0.0, 0.0, 0.0]
    for name, count in ((PAY, 7), (THROW, 6)):
        clip = clips[name]
        extra = clip["extras"]
        if len(extra["frames"]) != count or extra["actionDone"] != 5 or extra["loop"]:
            raise ValueError(f"Unexpected {name} timing")
        times, tracks, _ = read_tracks(actor, clip)
        keys = game_keys(extra, times)
        phase = np.interp(times, times[keys], np.arange(len(keys)))
        origin, basis = palm(actor, world_matrices(actor, tracks), fit, px)
        center, rot, shown = trajectory(name, phase, origin, basis)
        for path, values in (
            ("translation", center / px),
            ("rotation", Rotation.from_matrix(rot).as_quat()),
            ("scale", np.repeat(shown[:, None], 3, axis=1)),
        ):
            append_track(
                doc,
                binary,
                clip,
                (node, path),
                validate(values, path, len(times) - 1, False),
            )
        clip["samplers"][-1]["interpolation"] = "STEP"
