"""Preserve bridle, weapon and ground contacts in smooth mounted playback."""

import numpy as np
from scipy.spatial.transform import Rotation, Slerp

from carryfit import subset
from guard_restore_ik import apply, exp, log, norm, transpose, turn, unit
from mounted_restore_pose import evidence
from mounted_restore_stride import grazing, sole
from mounted_restore_weapon import grip_axis, orient, palm
from repair_cast import save, tracks_for
from stock_playback import sample_tracks, world_matrices, write_samples


def ease(x):
    t = np.clip(x, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def local(frame, xyz):
    return apply(transpose(frame[:, :3, :3]), xyz - frame[:, :3, 3])


def points(actor, world, indices):
    """Skin only the contact points on the bridle."""
    matrices = (world[:, actor.ids] @ actor.inv)[:, actor.j[indices], :3]
    return np.einsum(
        "ntwxy,ty,tw->ntx", matrices, actor.coords[indices], actor.w[indices]
    )


DISCS = np.array([19851, 30499])
POMMEL = 15229


def release(name, k):
    if "Dead" in name:
        return np.ones_like(k, dtype=float)
    if name.startswith("Dying"):
        return ease((k - 7.0) / 4.0)
    return np.zeros_like(k, dtype=float)


def transfer(left, right, orientation, progress):
    """Keep one palm on the shaft while presenting the grip to the other.

    Progress runs from the right-hand hold to the left-hand hold. Halfway
    through, the left palm has slid up the shaft and both hands are in contact.
    Reverse the parameter for a transfer in the other direction.
    """
    amount = ease(2.0 * np.minimum(progress, 1.0 - progress))
    ray = left - right
    change = turn(orientation[:, :, 2], unit(ray))
    shaft = exp(amount * change) @ orientation
    anchor = left - norm(ray) * amount * shaft[:, :, 2]
    return np.where(progress >= 0.5, anchor, right), shaft


def correct(a, clip, dense, px, steps, soles):
    """Return indices in the dense clock at which contact correction is needed."""
    m = world_matrices(a, dense)
    n = len(clip.extras["frames"])
    grid = np.arange(n * steps + 1)
    t = grid / steps
    k = np.minimum(n - 1, grid // steps)
    u = (t - k)[:, None]
    sides = evidence([(clip.name, i) for i in range(n)]).sides
    sides = np.append(sides, sides[0 if clip.extras["loop"] else -1])
    left_at_key = (sides == "Left").astype(float)
    left = left_at_key[k, None] + ease(u) * np.diff(left_at_key)[k, None]
    free = (sides[k] == "released") | (sides[k + 1] == "released")
    right = m[:, a.names["RightHand"]]
    other = m[:, a.names["LeftHand"]]
    barrel = m[:, a.names["Barrel"]]
    L = other[:, :3, 3] + other[:, :3, :3] @ palm("Left")
    R = right[:, :3, 3] + right[:, :3, :3] @ palm("Right")
    error = np.zeros(len(t))

    def translate(node, goal):
        values = dense[node, "translation"]
        error[:] = np.maximum(error, norm(values - goal)[:, 0] * px)
        values[:] = goal

    # The handle is parented to the right wrist, including during left-handed
    # holds. Interpolating that local translation alone makes the grip drift.
    handle = m[:, a.names["Handle"]]
    position = R + left * (L - R)
    base = right[:, :3, :3] @ orient(grip_axis("Right")[None])[0]
    end = other[:, :3, :3] @ orient(grip_axis("Left")[None])[0]
    orientation = base @ exp(log(transpose(base) @ end) * left)
    crossing = (sides[k] != sides[k + 1]) & ~free
    if np.any(crossing):
        take_left = sides[k + 1] == "Left"
        progress = np.where(take_left[:, None], u, 1.0 - u)
        position[crossing], orientation[crossing] = transfer(
            L[crossing], R[crossing], orientation[crossing], progress[crossing]
        )
    if np.any(free):
        # The dropped weapon must no longer follow either wrist.
        anchor = handle[::steps, :3, 3]
        position[free] = ((1.0 - u) * anchor[k] + u * anchor[k + 1])[free]
        turns = Rotation.from_matrix(handle[::steps, :3, :3])
        orientation[free] = Slerp(np.arange(n + 1), turns)(t[free]).as_matrix()
    translate("Handle", local(right, position))
    roll = transpose(right[:, :3, :3]) @ orientation
    angle = norm(log(transpose(handle[:, :3, :3]) @ orientation))[:, 0]
    error = np.maximum(error, angle * 18.0)
    dense["Handle", "rotation"][:] = Rotation.from_matrix(roll).as_quat()

    # Each strap has a rigid brass fixing on the cheek and a shared grip.
    contacts = points(a, m, [*DISCS, POMMEL])
    grip = L + left * (R - L)
    grip += release(clip.name, t)[:, None] * (contacts[:, 2] - grip)
    for i, side in enumerate((-1, 1)):
        translate(f"Rein{side}_0", local(barrel, contacts[:, i]))
        translate(f"Rein{side}_5", local(barrel, grip))

    # Interpolating hip and fetlock rotations independently can lift a
    # planted foot. Translate its branch by the exact sole discrepancy.
    for leg, vertices in soles.items():
        hoof = leg + "Hoof"
        joint = m[:, a.names[hoof]]
        floor = joint[:, 1, 3] + grazing(joint[:, :3, :3], vertices)
        planted = abs(floor[::steps]) * px < 0.03
        lift = np.where(planted[k] & planted[k + 1], floor, np.minimum(0.0, floor))
        delta = -lift[:, None] * barrel[:, 1, :3]
        translate(leg, dense[leg, "translation"] + delta)
    error[::steps] = 0.0
    # Linear interpolation error decreases quadratically with sample count.
    # Subdivide only as much as the worst drift of each interval requires.
    maximum = error[:-1].reshape(n, steps).max(1)
    target = np.sqrt(maximum / 0.014)
    choices = np.array([i for i in range(1, steps + 1) if steps % i == 0])
    count = choices[np.searchsorted(choices, target).clip(max=len(choices) - 1)]
    return np.flatnonzero(grid % (steps // count[k]) == 0)


def densify(native, destination, steps, px):
    if steps < 2 or native.resolve() == destination.resolve():
        raise ValueError("Provide a distinct destination and at least two subdivisions")
    a, d = subset(native, ("",))
    binary = bytearray(a.data)
    legs = ("LeftFore", "RightFore", "LeftHind", "RightHind")
    soles = {leg: sole(a, leg + "Hoof") for leg in legs}
    for c, doc in zip(a.a.animations, d["animations"], strict=True):
        if len(c.extras["frames"]) < 2:
            continue
        tr = tracks_for(a, c)
        dense = sample_tracks(a, c, tr, steps)
        idx = correct(a, c, dense, px, steps, soles)
        if len(idx) > len(c.extras["frames"]) + 1:
            write_samples(a, d, binary, c, doc, dense, idx, steps)
    d["asset"].setdefault("extras", {})["playbackSubdivisions"] = steps
    save(destination, d, binary)
