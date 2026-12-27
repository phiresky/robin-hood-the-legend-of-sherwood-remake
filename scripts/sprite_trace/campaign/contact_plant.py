"""Fit cyclic support to each actor's measured stride and recovery arc."""

import numpy as np
from fastbake import height
from precision_feet import _place
from refine_soldiers import world
from repair_cast import tracks_for

ACTIONS = {
    "RunningUpright",
    "WalkingUpright",
    "WalkingCrouched",
    "WalkingAlerted",
    "WalkingStairs",
    "WalkingStairsAlerted",
    "WalkingWithCorpse",
    *(
        stem + item
        for stem in ("StrafingRight", "StrafingLeft", "WalkingBackwards", "Walking")
        for item in ("Sword", "Shield")
    ),
}


def select(bank, actions):
    return actions & ACTIONS, repair, ("WaitingUpright",)


def _heading(action):
    if action.startswith("StrafingRight"):
        return np.array([-1.0, 0.0])
    if action.startswith("StrafingLeft"):
        return np.array([1.0, 0.0])
    return np.array([0.0, -1.0 if action.startswith("WalkingBackwards") else 1.0])


def _slip(points, floor, axis, steps):
    low = np.abs(points[:, 1] - floor) <= 1.25
    gap = points - np.roll(points, 1, axis=0)
    return np.linalg.norm(gap[:, [0, 2]] + steps[:, None] * axis, axis=1)[
        low & np.roll(low, 1)
    ]


def _support(points, floor, axis, steps, mounted, running):
    # Work in the actor frame. The distance on entering the destination
    # key is applied once, regardless of how long that pose is displayed.
    n = len(steps)
    diff = np.eye(n) - np.roll(np.eye(n), 1, axis=0)
    pos = points[:, [0, 2]]
    gap = diff @ pos + steps[:, None] * axis
    h = points[:, 1] - floor
    low = h < 1.9
    # A foot advancing relative to the body is in recovery, even when
    # the small source sprite merges the toes into the ground shadow.
    along = pos @ axis
    speed = diff @ along
    velocity = 0.6 * speed + 0.2 * (np.roll(speed, 1) + np.roll(speed, -1))
    contact = low & np.roll(low, 1)
    if _slip(points, floor, axis, steps).max(initial=0) < 1.15:
        return np.zeros_like(points)
    planted = contact & (velocity < -0.22)
    # A zero-distance key in a six-frame shuffle can hold the supporting
    # leg for a tick. Preserve the plant through this key.
    planted |= contact & (steps == 0) & (speed < 1.5)
    delta = np.zeros_like(points)
    d = diff[planted]
    if len(d):
        # A soft positional penalty keeps long support intervals close to
        # their source while allowing the support to cross the loop seam.
        shift = np.linalg.solve(0.09 * np.eye(n) + d.T @ d, -d.T @ gap[planted])
        cap = 1.45 if mounted else 1.90
        # Scale the entire correction together on a long step. Clipping
        # individual toes separately introduces a hitch halfway through.
        if not running and not mounted:
            cap = 0.60 if n >= 12 else 0.85
        delta[:, [0, 2]] = shift * min(
            1, cap / max(np.linalg.norm(shift, axis=1).max(), 0.001)
        )
    # Lift the toe on the passing leg. Taper out at a local extremum
    # rather than changing the planted leg's height to hide slippage.
    passing = np.maximum(velocity, np.roll(velocity, -1))
    active = planted | np.roll(planted, -1)
    recover = (passing > 0.75) & ~active
    apex = 2.2 if mounted else 2 if running else 1.8
    delta[recover, 1] = np.clip(apex - h[recover], 0, 2.1 if mounted else 1.65)
    return delta


def repair(bank, clip, actor, tracks, original):
    frames = clip.extras["frames"]
    if not clip.extras["loop"] or len(frames) < 4:
        return
    steps = np.array([row[1] for row in frames], float)
    if not np.any(steps):
        return
    mounted = bank.startswith("Knight")
    feet = [name for name in actor.names if name.endswith("Hoof")] or [
        "LeftToeBase",
        "RightToeBase",
    ]
    ids = [actor.names[f] for f in feet]
    px = height(bank) / np.ptp(actor.v[:, 1])
    idle = next(c for c in actor.a.animations if c.name == "WaitingUpright")
    neutral = tracks_for(actor, idle)
    floor = np.median(
        [
            world(actor, neutral, k)[ids, 1, 3] * px
            for k in range(len(idle.extras["frames"]))
        ],
        axis=0,
    )
    poses = np.stack([world(actor, tracks, k) for k in range(len(frames))])
    axis = _heading(clip.name)
    for foot, j, ground in zip(feet, ids, floor):
        points = poses[:, j, :3, 3] * px
        delta = _support(
            points, ground, axis, steps, mounted, clip.name == "RunningUpright"
        )
        # Shorter civilian strides often have repeated keys. Preserve the
        # spacing of the shins when the same pose is held for two steps.
        if clip.name == "RunningUpright" and bank.startswith(
            ("Child", "ManCivilian", "WomanCivilian", "TaxeCollector", "Priest")
        ):
            delta[:, [0, 2]] *= 0.56
        if bank in ("RobinHood", "RobinTown") and clip.name.startswith("Strafing"):
            # The leading boot passes under the hem during the side step.
            delta[:, [0, 2]] *= 0.65
        keys = np.flatnonzero(np.linalg.norm(delta, axis=1) > 0.09)
        if not len(keys):
            continue
        moved = points.copy()
        backup = {}
        for k in keys:
            pose = _place(actor, poses[k], foot, delta[k] / px)
            for key, quat in pose.items():
                if key not in backup:
                    backup[key] = tracks[key][keys].copy()
                tracks[key][k] = quat
            moved[k] = world(actor, tracks, k)[j, :3, 3] * px
        # A straight leg can reach its limit before the requested target.
        # Check the solved toe, including both ends of a wrapped interval.
        before = _slip(points, ground, axis, steps)
        after = _slip(moved, ground, axis, steps)
        if (
            not len(after)
            or after.max() > before.max() + 0.01
            or after.mean() >= before.mean() - 0.02
        ):
            for key, prior in backup.items():
                tracks[key][keys] = prior
