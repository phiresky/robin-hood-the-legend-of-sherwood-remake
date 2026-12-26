"""Refine Little John's staff strikes and distribute arm twist across each arc."""

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import align, unit
from refine_guards import hull, refine
from refine_staff import grip_adjustment, palm
from repair_mounted import _dimensions
from repair_staff import grasp


def select(bank, actions):
    extra = {
        "UsingLever",
        "TransitionRaisingSword",
        "TransitionLoweringSword",
        "ParryingLowLeftSmalltalk",
        "Hitting",
        "HittingTarget",
    }
    return (
        {
            a
            for a in actions
            if bank == "LittleJohn" and (a.startswith("Striking") or a in extra)
        },
        repair,
        (),
    )


def _cost(a, b):
    angle = np.degrees(2 * np.arccos(np.clip(abs(a @ b.T), 0, 1)))
    return angle**2 + 15 * np.maximum(angle - 80, 0) ** 2


def _search(arm, fore, axes, origins, step, radius):
    # Explore three angles together so a near-straight elbow can turn
    # without a matching spin of the shoulder or wrist.
    grid = np.arange(-radius, radius + 1) * step
    offsets = np.stack(np.meshgrid(grid, grid, grid), -1).reshape(-1, 3)
    cost = 0
    back = []
    path = []
    for i, (roll, turn, bend, elbow, upper_axis, lower_axis) in enumerate(axes):
        angles = (origins[i] + offsets + 180) % 360 - 180
        a, f, e = angles.T

        def rotation(axis, degrees):
            return Rotation.from_rotvec(np.radians(degrees)[:, None] * axis)

        up = rotation(upper_axis, a)
        down = rotation(lower_axis, f)
        pole = rotation(bend, e)
        delta = pole.apply(elbow) - elbow
        current = ((pole * roll * up).as_quat(), (up.inv() * turn * down).as_quat())
        pose = 0.075 * (a * a + f * f) + 105 * np.sum(delta * delta, axis=1)
        if i in (0, len(axes) - 1):
            # Maintain the connection to the adjacent action.
            pose += 5 * (
                _cost(arm[i : i + 1], current[0])[0]
                + _cost(fore[i : i + 1], current[1])[0]
            )
        if i:
            previous = path[-1][1]
            steps = (
                cost[:, None]
                + _cost(previous[0], current[0])
                + _cost(previous[1], current[1])
            )
            back.append(steps.argmin(axis=0))
            cost = steps.min(axis=0)
        cost = cost + pose
        path.append((angles, current))
    choice = int(cost.argmin())
    new_arm = arm.copy()
    new_fore = fore.copy()
    for i in reversed(range(len(axes))):
        angles, current = path[i]
        origins[i] = angles[choice]
        new_arm[i] = current[0][choice]
        new_fore[i] = current[1][choice]
        if i:
            choice = back[i - 1][choice]
    return new_arm, new_fore


def _twist(actor, tracks, n, side, h, px):
    arm = tracks[side + "Arm", "rotation"][:n]
    fore = tracks[side + "ForeArm", "rotation"][:n]
    if max(np.max(_cost(v[:-1], v[1:]).diagonal()) for v in (arm, fore)) < 80**2:
        return
    upper_axis, lower_axis = [
        unit(np.array(actor.nodes[actor.names[side + child]].translation))
        for child in ("ForeArm", "Hand")
    ]
    axes = []
    for i in range(n):
        m = actor.transforms({key: v[i] for key, v in tracks.items()})
        shoulder = m[actor.names[side + "Arm"], :3, 3]
        elbow = m[actor.names[side + "ForeArm"], :3, 3] - shoulder
        parent = m[actor.names[side + "Shoulder"], :3, :3]
        # Swing the elbow around the shoulder-palm line, preserving the
        # grip. Counter upper-arm twist locally at the forearm.
        axis = unit(parent.T @ (palm(actor, m, side, h) - shoulder))
        axes.append(
            (
                Rotation.from_quat(arm[i]),
                Rotation.from_quat(fore[i]),
                axis,
                parent.T @ elbow * px,
                upper_axis,
                lower_axis,
            )
        )
    origins = np.zeros((n, 3))
    for step, radius in ((50, 3), (15, 2), (5, 2)):
        new_arm, new_fore = _search(arm, fore, axes, origins, step, radius)
    arm[:] = new_arm
    fore[:] = new_fore


def repair(bank, clip, actor, tracks, original):
    bind, h, px = _dimensions(actor, bank)
    n = len(clip.extras["frames"])
    previous = None
    temp = dict(tracks)
    for path in ("translation", "rotation"):
        temp["Pole", path] = tracks["Staff", path]
    for k in range(n):
        sides = grasp(bank, clip.name, k, n)
        target = hull(bank, clip.name, k)
        if target:
            refine(
                actor, temp, k, px, target, False, False, preserve_hands=len(sides) != 2
            )
        m = actor.transforms({key: v[k] for key, v in tracks.items()})
        base = tracks["Staff", "translation"][k]
        axis = Rotation.from_quat(tracks["Staff", "rotation"][k]).as_matrix()[:, 1]
        if clip.name in ("StrikingRoundLeftSword", "StrikingLeftSword"):
            # During the follow-through the two ends of the symmetrical
            # staff become ambiguous. Follow grip order through the sweep.
            if (palm(actor, m, "Right", h) - palm(actor, m, "Left", h)) @ axis < 0:
                axis = -axis
            if previous is None:
                previous = Rotation.from_quat(
                    tracks["Staff", "rotation"][k]
                ).as_matrix()
            previous = align(previous[:, 1], axis) @ previous
            tracks["Staff", "rotation"][k] = Rotation.from_matrix(previous).as_quat()
        for side in sides:
            hand = palm(actor, m, side, h)
            grip = base + ((hand - base) @ axis) * axis
            if np.linalg.norm(hand - grip) * px > 0.07:
                grip_adjustment(actor, tracks, k, side, m, grip, bind, h)
    for side in ("Right", "Left"):
        _twist(actor, tracks, n, side, h, px)
