"""Keep Robin's palms on the ledge between measured poses.

The hands move as the weight shifts. Follow that path in the continuous
world frame even when the sprite's map origin changes in the middle.
"""

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.spatial.transform import Rotation

from guard_restore_ik import apply, arm, exp, norm, transpose, turn, unit
from guard_restore_prone_ik import correct, elbow
from hand_intersections import hand_mask
from stock_playback import world_matrices


def palm_center(actor, side):
    """Use a stable wrist-space marker inside the fitted glove."""
    bind = actor.transforms()[actor.names[side + "Hand"]]
    points = actor.v[hand_mask(actor, side)]
    if not len(points):
        raise ValueError(f"{side}: missing glove surface")
    bounds = np.percentile(points, [2, 98], axis=0)
    return np.linalg.solve(bind[:3, :3], bounds.mean(0) - bind[:3, 3])


def redirect(start, joint, end, goal):
    """Preserve both lengths, the elbow bend plane and the local wrist pose."""
    axis = unit(end - start)
    toward = unit(goal - start)
    upper = norm(joint - start)
    lower = norm(end - joint)
    # A perfectly straight elbow loses its bend direction. Stop just short
    # of extension for targets beyond the arm's reach, in pixel units.
    distance = np.clip(
        norm(goal - start), abs(upper - lower) + 0.01, upper + lower - 0.045
    )
    target = start + toward * distance
    guide = start + apply(exp(turn(axis, toward)), joint - start)
    pivot = elbow(start, target, upper, lower, guide)
    return (
        exp(turn(unit(joint - start), unit(pivot - start))),
        exp(turn(unit(end - joint), unit(target - pivot))),
    )


def span(layout, count):
    """Return contact limits and the directed step over the edge."""
    if len(layout) != 4 or any(type(i) is not int for i in layout):
        raise ValueError("Invalid ledge contact keys")
    first, last, before, after = layout
    if not (
        0 <= first <= min(before, after)
        and abs(before - after) == 1
        and max(before, after) <= last < count
    ):
        raise ValueError("Invalid ledge contact interval")
    return first, last, before, after


def lift_knee(actor, tracks, world, phase, before, after):
    """Pass the left knee inside the planted glove, also in reverse."""
    # Guide the knee inward before the boot clears the lip. Rotate the
    # whole leg at the hip so the knee and ankle bends stay fixed.
    f = (phase - before) / (after - before)
    ix = np.flatnonzero((f > 0) & (f < 1))
    if not len(ix):
        return
    weight = PchipInterpolator([0, 0.62, 1], [0, 1, 0])(f[ix])
    swing = exp(np.radians(weight[:, None] * [0.5, -8.5, -20.4]))
    hips = world[ix, actor.names["Hips"], :3, :3]
    hips = transpose(unit(transpose(hips)))
    local = transpose(hips) @ swing @ hips
    q = tracks["LeftUpLeg", "rotation"]
    q[ix] = Rotation.from_matrix(
        local @ Rotation.from_quat(q[ix]).as_matrix()
    ).as_quat()


def refine(actor, tracks, px, native, times, phase, layout):
    first, last, before, after = span(layout, len(native) - 1)
    pick = np.setdiff1d(np.arange(native[first] + 1, native[last]), native)
    if not len(pick):
        return
    world = world_matrices(actor, tracks)
    lift_knee(actor, tracks, world, phase, before, after)
    for side in ("Right", "Left"):
        nodes, points, frames, _ = arm(actor, side, world, px)
        hand = world[:, nodes[-1], :3, :3]
        center = points[:, 3] + (hand @ palm_center(actor, side)) * px
        goal = PchipInterpolator(times[native], center[native])(times[pick])
        upper, lower = redirect(points[pick, 1], points[pick, 2], center[pick], goal)
        basis = frames[pick]
        pose = basis.copy()
        pose[:, 1] = upper @ basis[:, 1]
        pose[:, 2:] = lower[:, None] @ basis[:, 2:]
        correct(actor, tracks, pick, nodes, basis, pose)
