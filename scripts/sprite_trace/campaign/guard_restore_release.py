"""Guide the guards' hands through releases and catches between traced poses."""

import numpy as np
from guard_restore_clearance import move, separate
from guard_restore_hand import LAYOUTS, palm_frame
from guard_restore_ik import (
    advance,
    apply,
    arm,
    exp,
    grip_system,
    log,
    norm,
    regularize,
    transpose,
    unit,
)
from scipy.spatial.transform import Rotation
from stock_playback import world_matrices


def fractions(tracks, bank, side):
    curve = tracks.get((side + "Curl1", "rotation"))
    if curve is None:
        return np.zeros(len(next(iter(tracks.values()))))
    return Rotation.from_quat(curve).magnitude() / LAYOUTS[bank, side].pivots[0][2]


def groups(condition):
    indices = np.flatnonzero(condition)
    if len(indices):
        yield from np.split(indices, np.flatnonzero(np.diff(indices) > 1) + 1)


def open_hand(world, actor, amount):
    visible = norm(world[:, actor.names["Pole"], :3, 1])[:, 0] > 0.05
    return (amount < 0.001) & visible


def support_samples(actor, bank, px, tracks):
    """Split fast free passes and hand changes while the shaft is visible."""
    world = world_matrices(actor, tracks)
    pole = world[:, actor.names["Pole"]]
    cut = np.zeros(len(world) - 1, bool)
    for side in ("Left", "Right"):
        amount = fractions(tracks, bank, side)
        step = np.abs(np.diff(amount))
        visible = norm(pole[:, :3, 1])[:, 0] > 0.05
        cut |= (step > 0.065) & visible[:-1] & visible[1:]
        free = open_hand(world, actor, amount)
        if not free.any():
            continue
        point = world[:, actor.names[side + "Grasp"], :3, 3]
        p = (point - pole[:, :3, 3]) * px
        along = unit(pole[:, :3, 1])
        d = (p * along).sum(1)
        radial = p - along * d[:, None]
        near = norm(radial).ravel() < 6
        fast = (norm(np.diff(radial, axis=0))[:, 0] > 2) | (np.abs(np.diff(d)) > 2)
        cut |= free[:-1] & free[1:] & (near[:-1] | near[1:]) & fast
    return cut


def ease(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def close_arm(anchors, bases, center, axis, targets, directions, rest, progress):
    """Ease into contact over the whole interval. Lock both endpoints."""
    n = len(anchors)
    segments = np.empty_like(anchors)
    segments[:, :-1] = apply(transpose(bases[:, :-1]), np.diff(anchors, axis=1))
    segments[:, 3] = center
    # Seed with the local swing toward the closed joint chain.
    local = bases.copy()
    local[:, 1:] = transpose(bases[:, :-1]) @ bases[:, 1:]
    towards = log(transpose(local) @ local[-1])
    pose = local @ exp(towards * ease((progress - 0.15) / 0.58)[:, None, None])
    for col in range(1, 4):
        pose[:, col] = pose[:, col - 1] @ pose[:, col]
    plane = np.eye(3) - directions[:, :, None] * directions[:, None, :]
    along = unit(segments[:, 2])
    weights = np.repeat([14.0, 1.4, 0.95, 1.0], 3)
    coupling = np.tile(np.repeat([2.0, 1.0, 1.0, 0.75], 3), (n - 1, 1)) * 275
    # Raise stiffness near the pole while retaining the free end's motion.
    falloff = ease((progress + 0.12) / 0.65)
    for count, factor, power in (
        (12, 2, 3),
        (17, 30, 6),
        (20, 850, 10),
        (7, 15000, 16),
    ):
        gain = (factor * falloff**power)[:, None, None]
        for _ in range(count):
            extents, _, _, jac, goal = grip_system(
                pose, segments, anchors, targets, directions, axis, plane, axial=0.18
            )
            blocks = np.tile(np.diag(weights + 1.5), (n, 1, 1))
            rhs = np.zeros((n, 12))
            regularize(
                blocks, rhs, pose, bases, extents, rest, along, coupling, weights
            )
            jt = transpose(jac) * gain
            blocks += jt @ jac
            rhs += apply(jt, goal)
            blocks[[0, -1]] += np.eye(12) * 1e9
            pose = advance(pose, blocks, rhs, coupling, 0.2, 0.48)
            pose[[0, -1]] = bases[[0, -1]]
    return pose


def catch(actor, bank, px, side, tracks, world, keys, u):
    """Approach from the open side of the palm before curling the fingers."""
    # Draw the thumb back just past its grip angle to clear the wood.
    fingers = ease((u - 0.52) / 0.48)
    thumb = ease(u / 0.51) * (1.12 - 0.12 * fingers**4)
    layout = LAYOUTS[bank, side]
    active = world[keys]
    pole = active[:, actor.names["Pole"]]
    origins = pole[:, :3, 3] * px
    directions = unit(pole[:, :3, 1])
    marker = active[:, actor.names[side + "Grasp"], :3, 3] * px
    station = np.sum((marker - origins) * directions, axis=1)
    station = station + (station[-1] - station) * ease((u - 0.20) / 0.49)
    targets = origins + directions * station[:, None]
    nodes, anchors, bases, rest = arm(actor, side, active, px)
    b = actor.transforms()[nodes[3], :3, :3]
    local = np.linalg.solve(b, palm_frame(side))
    local /= np.linalg.norm(local, axis=0, keepdims=True)
    axis = local[:, 2]
    # The opening is asymmetric. Keep the shaft between the thumb pad and
    # the fingertips. A hand starting above the spear socket must arc over it.
    stages = [0, 0.28, 0.44, 0.55, 0.65, 0.76, 0.9, 1]
    shift = np.interp(u, stages, [4, 3.8, 2.5, 0.78, 0.26, 0.18, 0.07, 0])
    if bank == "Guard B" and station[0] > 28 and station[-1] > 20:
        lead = 1 - ease((u - 0.34) / 0.21)
        reach = np.interp(u, stages, [12, 8, 4, 1.4, 0.66, 0.29, 0.05, 0]) + 3 * lead
        shift -= 5 * lead
    else:
        reach = np.interp(u, stages, [10, 7.2, 3.8, 1.4, 0.66, 0.29, 0.05, 0])
    center = (
        layout.grasp + np.column_stack([shift, -reach, np.zeros_like(u)])
    ) @ local.T
    pose = close_arm(anchors, bases, center, axis, targets, directions, rest, u)
    move(actor, tracks, nodes, bases, pose, keys, slice(1, -1))
    for i, (_, _, theta) in enumerate(layout.pivots):
        name = side + "Curl" + (str(i + 1) if i < 3 else "Thumb" + str(i - 2))
        values = tracks[name, "rotation"].copy()
        p = fingers if i < 3 else thumb
        values[keys[1:-1]] = Rotation.from_rotvec(
            p[1:-1, None] * theta * axis * (1 if side == "Right" else -1)
        ).as_quat()
        tracks[name, "rotation"] = values


def guide(actor, bank, px, tracks, model, loop):
    """Keep held keys fixed. Move free keys only where a hand hits the pole."""
    result = tracks.copy()
    world = world_matrices(actor, tracks)
    for side in ("Left", "Right"):
        amount = fractions(tracks, bank, side)
        free = open_hand(world, actor, amount)
        for keys in groups(free):
            separate(
                actor, bank, px, side, result, keys, model, loop=loop and free.all()
            )
        for group in groups((amount > 0.001) & (amount < 0.999)):
            if group[0] == 0 or group[-1] == len(amount) - 1:
                raise ValueError("Incomplete guard grip transition")
            keys = np.arange(group[0] - 1, group[-1] + 2)
            if amount[keys[-1]] < amount[keys[0]]:
                keys = keys[::-1]
            if (
                not free[keys[0]]
                or amount[keys[-1]] < 0.999
                or (np.diff(amount[keys]) < -0.001).any()
            ):
                raise ValueError("Expected an open-to-held grip")
            catch(
                actor,
                bank,
                px,
                side,
                result,
                world_matrices(actor, result),
                keys,
                amount[keys],
            )
            separate(actor, bank, px, side, result, keys, model, closing=True)
    for key, values in result.items():
        if values is not tracks[key]:
            values[-1] = values[0 if loop else -2]
    return result
