"""Plant Little John's boots while Robin balances on his shoulders."""

import numpy as np
from scipy.integrate import cumulative_trapezoid
from scipy.interpolate import PchipInterpolator
from scipy.spatial.transform import Rotation

from forest_stance import Leg, knee_direction
from leg_posture import ease, orientation, transpose
from skin import skin_batch, skin_rows
from stock_playback import world_matrices

WALK = "WalkingCarryingOnShoulders"
TICKS = 28
DISTANCE = 2
# The two impacts in this action occur 13 ticks apart. The second foot
# has a longer support phase to carry the remaining 15 ticks of the loop.
CONTACT = {"Left": (3.25, 13.65), "Right": (16.25, 15.15)}


def cycle(ticks, side):
    """Return local phase, toe-off, normalized swing and its elevation curve."""
    impact, duration = CONTACT[side]
    phase = (ticks - impact) % TICKS
    swing = np.clip((phase - duration) / (TICKS - duration), 0, 1)
    return phase, duration, swing, np.sin(swing * np.pi) ** 2


def stride(ticks, side):
    """In-place ankle path before rolling the sole, in game pixels."""
    phase, end, swing, air = cycle(ticks, side)
    travel = TICKS * DISTANCE * ease(swing) + air * (0.15 - 9 * (swing - 0.5))
    # Clear the rear toe promptly and slow as the boots pass each other.
    travel += 2.6 * ease(swing / 0.20) * ease((0.54 - swing) / 0.34)
    z = 12.65 - DISTANCE * phase + travel
    sign = 1 if side == "Left" else -1
    x = sign * (4.07 + 0.48 * air) - 0.12
    knee = knee_direction(sign * (0.7 + 2.0 * air))
    pitch = [
        (0, -15),
        (1.3, -13),
        (3.6, 0),
        (end - 6, 0),
        (end - 3, 16),
        (end, 37),
        (end + 1.5, 43),
        (end + 0.4 * (TICKS - end), 31),
        (end + 0.72 * (TICKS - end), 5),
        (26.5, -10),
        (TICKS, -15),
    ]
    tilt = PchipInterpolator(*np.array(pitch).T)(phase)
    return x, z, 0.019 + 1.65 * air, sign, np.deg2rad(tilt), knee


def roll(sole, yaw, tilt):
    """Roll the boot from heel to toe without sliding the contact point.

    During rotation about X the forward velocity of the touching vertex
    per radian equals its height relative to the ankle. Integrating the
    ankle height gives the compensating motion even as contact moves to
    another vertex on the curved toe.
    """
    turn = Rotation.from_euler("y", yaw, degrees=True).as_matrix()
    points = sole @ turn.T
    theta = np.deg2rad(np.arange(-18.0, 46.0, 0.25))
    height = -np.min(
        np.cos(theta)[:, None] * points[:, 1] - np.sin(theta)[:, None] * points[:, 2],
        axis=1,
    )
    offset = cumulative_trapezoid(height, theta, initial=0.0)
    offset -= np.interp(0.0, theta, offset)
    foot = Rotation.from_euler("x", tilt[:, None]).as_matrix() @ turn
    return np.interp(tilt, theta, height), np.interp(tilt, theta, offset), foot


def sway(actor, tracks, ticks):
    """Move the pelvis under the stationary platform shared by both loops."""
    world = world_matrices(actor, tracks)
    hip, low, root = (actor.names[k] for k in ("Hips", "Spine02", "Armature"))
    phase = 2 * np.pi * (ticks - 3.1) / TICKS
    angles = np.column_stack(
        (-7 * np.cos(phase), 6.72 * np.sin(phase), 0.75 * np.sin(2 * phase))
    )
    delta = Rotation.from_euler("yzx", angles, degrees=True).as_matrix()
    pelvis = delta @ orientation(world[0, hip])
    for name, local in (
        ("Hips", transpose(orientation(world[0, root])) @ pelvis),
        ("Spine02", transpose(pelvis) @ orientation(world[0, low])),
    ):
        tracks[name, "rotation"] = Rotation.from_matrix(local).as_quat()
    # Vertices of the shoulder cape blend several spine joints. Preserve
    # their full transforms, including the lowest spine bone.
    goal = world[0, low, :3, 3]
    moved = world_matrices(actor, tracks)[:, low, :3, 3]
    tracks["Hips", "translation"] += 100 * (goal - moved)


def boot_ids(actor, side):
    slot = actor.j[np.arange(len(actor.j)), actor.w.argmax(axis=1)]
    names = np.array([actor.nodes[i].name for i in actor.ids])
    return np.flatnonzero(np.isin(names[slot], [side + "Foot", side + "ToeBase"]))


def walk(actor, px, hold, ticks):
    tracks = {
        key: np.repeat(v[:1], len(ticks), axis=0).astype(float)
        for key, v in hold.items()
    }
    sway(actor, tracks, ticks)
    bind = actor.transforms()
    verts = actor.skin(bind) * px
    world = world_matrices(actor, tracks)
    for side in CONTACT:
        x, z, level, yaw, tilt, knee = stride(ticks, side)
        ids = boot_ids(actor, side)
        sole = verts[ids] - bind[actor.names[side + "Foot"], :3, 3] * px
        height, offset, foot = roll(sole, yaw, tilt)
        ankle = np.column_stack((x, height + level, z + offset))
        leg = Leg(actor, bind, world, px, side)
        leg.place(tracks, ankle, foot, knee)
        # Some vertices blend with the shin. Correct the actual contact
        # after skinning, leaving knee swing and ankle rotation intact.
        rows = skin_rows(actor, ids)
        for _ in range(2):
            pose = world_matrices(actor, tracks)
            points = skin_batch(rows, pose[:, actor.ids] @ actor.inv) * px
            ankle[:, 1] += level - points[:, :, 1].min(1)
            leg.place(tracks, ankle, foot, knee)
    return tracks
