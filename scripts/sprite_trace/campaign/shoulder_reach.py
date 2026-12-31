"""Plant Robin's wrists on the cape, then clear the knees and the upright staff."""

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.spatial.transform import Rotation

from guard_restore_ik import apply, exp, transpose, unit
from leg_posture import orientation


def curve(values, u, rotation=False):
    """Interpolate a small number of pose controls in a consistent hemisphere."""
    x = np.asarray(values, dtype=float)
    if rotation:
        flip = (x[:-1] * x[1:]).sum(axis=1) < 0
        x = x * np.r_[1, np.cumprod(1 - 2 * flip)][:, None]
    y = PchipInterpolator(np.arange(len(x)), x)(u)
    return unit(y) if rotation else y


def arc(u, at, bias=0.0):
    """A signed bias moves the crest earlier or later without moving the ends."""
    t = np.clip(u - at, 0, 1)
    return 4 * t * (1 - t) * (1 + bias * (2 * t - 1))


def palm(data, hand, side, u, px):
    # Positions and axes are in Robin's world space. Keys 1 through 3 are
    # almost identical as he pushes off against both sides of John's cape.
    axes = np.array(data["axes"])
    pos = curve(hand[:, :3, 3] * px, u)
    q = Rotation.from_matrix(orientation(hand[:5]) @ axes).as_quat()
    frame = Rotation.from_quat(curve(q, u, True)).as_matrix()
    swivel = curve(data["swivel"], u)
    twist = curve(data["twist"], u)
    pos += np.outer(arc(u, 0), [0, 2.65, -0.45])
    t = np.clip(u - 3, 0, 1)
    release = arc(u, 3)
    if side == "Left":
        pos += np.outer(release, [6, 1.65, -2.7])
        pos += np.outer(arc(u, 3, -0.84), [2, 0, 2.7])
        pos += np.outer(arc(u, 3, -0.48), [-0.45, 2.9, 0])
        swivel += 18 * arc(u, 3, -0.89)
    else:
        pos += np.outer(arc(u, 0, -0.55), [-2.15, 0, -1.8])
        pos += np.outer(release, [-6, 1.65, -2.7])
        pos += np.outer(arc(u, 3, -0.48), [-3, 2.3, 2.6])
        swivel += 9 * arc(u, 1, -0.38) + 8 * arc(u, 3, -0.48)
        # Cock the wrist just before it passes the top of John's staff.
        late = release * t**2
        pos += np.outer(late, [3.1, 0, -5.75])
        frame = exp(np.outer(np.deg2rad(38 * late), [1, 0, 0])) @ frame
    return pos, frame @ axes.T, swivel, twist


def basis(axis, hinge):
    x = unit(axis)
    z = unit(np.cross(x, hinge))
    return np.stack((x, np.cross(z, x), z), axis=-1)


def solve(rest, shoulder, target, hand, swivel, twist, sign, px):
    """Two rigid arm links, with axial wrist roll shared by the forearm."""
    upper, lower = np.diff(rest[:, :3, 3], axis=0) * px
    a, b = np.linalg.norm(upper), np.linalg.norm(lower)
    reach = np.linalg.norm(target - shoulder, axis=1)
    if np.any((reach >= a + b) | (reach <= abs(a - b))):
        raise ValueError("Unreachable shoulder support")
    axis = unit(target - shoulder)
    pole = np.array([sign, 0, 0])
    pole = unit(pole - (axis @ pole)[:, None] * axis)
    pole = apply(exp(axis * np.deg2rad(sign * swivel)[:, None]), pole)
    height = (a * a + reach * reach - b * b) / (2 * reach)
    radius = np.sqrt(np.maximum(0, a * a - height * height))
    elbow = shoulder + axis * height[:, None] + pole * radius[:, None]
    x, y = elbow - shoulder, target - elbow
    joint = unit(np.cross(x, y))
    hinge = unit(np.cross(upper, lower))
    bind = orientation(rest)
    arm = basis(x, joint) @ basis(upper, hinge).T @ bind[0]
    fore = basis(y, joint) @ basis(lower, hinge).T @ bind[1]
    delta = (hand @ bind[2].T) @ transpose(fore @ bind[1].T)
    q = Rotation.from_matrix(delta).as_quat()
    around = unit(y)
    angle = 2 * np.arctan2(np.sum(q[:, :3] * around, axis=1), q[:, 3])
    angle = (angle + np.pi) % (2 * np.pi) - np.pi
    fore = exp(around * (angle * twist)[:, None]) @ fore
    return arm, fore, hand


def plant(actor, tracks, bind, world, data, px, u, native):
    # Key 4 releases the last palm. The final interval to the balance loop
    # keeps the authored arm swing, including the underlying finger motion.
    active = u <= 4
    for side, sign in (("Left", 1), ("Right", -1)):
        names = [side + part for part in ("Arm", "ForeArm", "Hand")]
        ids = [actor.names[name] for name in names]
        target = palm(data[side], world[native, ids[-1]], side, u[active], px)
        shoulder = world[active, ids[0], :3, 3] * px
        rotations = solve(bind[ids], shoulder, *target, sign, px)
        parent = orientation(world[active, actor.names[side + "Shoulder"]])
        for node, rotation in zip(names, rotations, strict=True):
            tracks[node, "rotation"][active] = Rotation.from_matrix(
                transpose(parent) @ rotation
            ).as_quat()
            parent = rotation
