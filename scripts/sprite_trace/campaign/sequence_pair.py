"""Refine paired poses with the original frame counts and map origins."""

import numpy as np
from batches import height
from motion_robin import _cloud, _register
from refine_guards import setup
from refine_robin import _world
from repair_cast import tracks_for
from repair_guards import VIEWER, embedded_frames, fit
from repair_heroes import _evidence, _head
from repair_robin import _pose, _reach, _unit
from scipy.spatial.transform import Rotation

RAISE = "TransitionWaitingUprightCarryingCorpse"
LOWER = "TransitionCarryingCorpseWaitingUpright"
HOLD = "WaitingWithCorpse"
WALK = "WalkingWithCorpse"
REACT = {"BeingStrangled", "Placeholder155"}
EXEC = "ExecutingSword"


def coherent_actions(accepted, changed):
    """Keep lift, hold and release on a single version of the shared pose."""
    result = set(accepted)
    groups = [{RAISE, HOLD, WALK, LOWER}]
    for name in changed:
        if name.startswith("BeingLifted"):
            suffix = name.removeprefix("BeingLifted")
            groups.append(
                {
                    verb + suffix
                    for verb in ("BeingLifted", "BeingCarried", "BeingDropped")
                }
            )
    for group in groups:
        if group.intersection(changed) and not group.issubset(accepted):
            result.difference_update(group)
    return result


def select(bank, actions):
    wanted = set()
    if bank == "WillScarlet":
        wanted = {"Strangling"}
    if bank in ("LittleJohn", "MerryManC"):
        wanted = {RAISE, LOWER, HOLD, WALK}
    if bank.startswith(("Guard A", "Guard B")):
        wanted = (
            REACT
            | {EXEC}
            | {
                a
                for a in actions
                if a.startswith(("BeingLifted", "BeingCarried", "BeingDropped"))
            }
        )
    return actions & wanted, repair, ()


def repair(bank, clip, actor, tracks, original):
    if not hasattr(actor, "pair_solutions"):
        actor.pair_solutions = {}
    name = clip.name
    reference = (
        RAISE
        if name in (LOWER, HOLD)
        else name.replace("BeingDropped", "BeingLifted").replace(
            "BeingCarried", "BeingLifted"
        )
    )
    if reference not in actor.pair_solutions:
        ref = next(c for c in actor.a.animations if c.name == reference)
        actor.pair_solutions[reference] = solve(bank, actor, ref)
    # The held pose is the last lift frame. Reverse the same solution for
    # release so the passenger and the carrier agree at both clip boundaries.
    for key, v in actor.pair_solutions[reference].items():
        poses = v[:-1]
        if name == LOWER or name.startswith("BeingDropped"):
            poses = poses[::-1]
        if name == HOLD or name.startswith("BeingCarried"):
            poses = poses[-1:]
        tracks[key] = np.vstack([poses, poses[-1]])


def solve(bank, actor, clip):
    tracks = {key: v.copy() for key, v in tracks_for(actor, clip).items()}
    px = height(bank) / np.ptp(actor.skin(actor.transforms())[:, 1])
    data = setup(actor)
    key = clip.extras["actionId"]
    name = clip.name
    frames = embedded_frames(VIEWER, bank, key)
    for k in range(len(clip.extras["frames"])):
        old = _world(actor, tracks, k)
        body, _ = _cloud(bank, key, k)
        if len(body) > 100:
            _register(actor, tracks, k, body, data, px, True)
        world = _world(actor, tracks, k)
        if bank.startswith("Guard"):
            if name in REACT:
                center, axis, _, _ = fit([f[k] for f in frames], False)
                if axis[1] < 0:
                    axis = -axis
                side = "Right" if bank.startswith("Guard A") else "Left"
                wrist = world[side + "Hand"][:3, 3] * px
                offset = np.clip((wrist - center) @ axis, -9, 9)
                grip = _reach(side, (center + offset * axis) / px, world, tracks, k)
                _pose(tracks, "Pole", k, grip - (offset + 5) * axis / px, axis)
            else:
                # The existing spear sweep is well supported even in views
                # where the grip is hidden by the carrier's arm.
                shaft = tracks["Pole", "translation"][k]
                axis = Rotation.from_quat(tracks["Pole", "rotation"][k]).as_matrix()[
                    :, 1
                ]
                grips = {}
                for side in ("Left", "Right"):
                    p = old[side + "Hand"][:3, 3]
                    target = shaft + axis * ((p - shaft) @ axis)
                    if np.linalg.norm(p - target) * px < 5:
                        grips[side] = target
                        _reach(side, target, world, tracks, k)
                if name.startswith("BeingLifted") and grips:
                    # Use the smallest correction that keeps at least one
                    # palm on the shaft while the passenger folds forward.
                    offsets = {}
                    for side, target in grips.items():
                        shoulder = world[side + "Arm"][:3, 3]
                        nearest = target + axis * np.clip(
                            (shoulder - target) @ axis, -0.18, 0.18
                        )
                        palm = _reach(side, nearest, world, tracks, k)
                        offsets[side] = palm - nearest
                        grips[side] = nearest
                    delta = min(offsets.values(), key=np.linalg.norm)
                    tracks["Pole", "translation"][k] += delta
                    for side, target in grips.items():
                        _reach(side, target + delta, world, tracks, k)
        elif bank == "WillScarlet":
            _strangle(k, tracks, world, px)
        elif bank == "MerryManC":
            stage = 2 if name == WALK else k
            grip, axis = np.array(_CLUB[stage], float).reshape(2, 3)
            target = np.array([(6, 27, 9), (16, 28, 12), (15, 47, 10)][stage])
            _reach("Left", target / px, world, tracks, k)
            hand = _reach("Right", grip / px, world, tracks, k)
            _pose(tracks, "Club", k, hand, _unit(axis))
    return tracks


_CLUB = [(-10, 30, 11, -4, 20, -5), (-8, 26, 13, -8, 13, -11), (-5, 41, 13, -4, 21, -4)]


def _strangle(k, tracks, world, px):
    ball = _head(_evidence("WillScarlet", "Strangling", k), np.array([10, 25, 0]), True)
    if ball is None:
        return
    # Will needs both hands. The ball remains at his left hip as he reaches
    # forward, then swings back under gravity on release.
    eye = ball + [0, 0.154 * height("WillScarlet"), 0]
    axis = _unit(np.array([0.18, 0.45, 1.0]))
    base = eye - 0.226 * height("WillScarlet") * axis
    if k in (0, 12):
        base = _reach("Left", np.array([9, 32, 1]) / px, world, tracks, k) * px
        axis = _unit(eye - base)
        eye = base + 0.226 * height("WillScarlet") * axis
    _pose(tracks, "Flail", k, base / px, axis)
    # Start from one hanging orientation so a nearly vertical chain does
    # not acquire a different axial spin from each previous hand pose.
    tracks["Chain", "rotation"][k] = [1, 0, 0, 0]
    _pose(tracks, "Chain", k, eye / px, _unit(ball - eye))
    if 1 <= k <= 11:
        left, right = np.array(_REACH[k - 1], float).reshape(2, 3)
        _reach("Left", left / px, world, tracks, k)
        _reach("Right", right / px, world, tracks, k)


_REACH = [
    (9, 43, 20, -8, 33, 18),
    (9, 45, 21, -6, 42, 19),
    (9, 45, 20, -1, 42, 18),
    (8, 44, 13, 5, 42, 14),
    (7, 44, 10, 7, 43, 11),
    (7, 44, 10, 7, 43, 11),
    (7, 44, 10, 7, 43, 11),
    (7, 44, 10, 7, 43, 11),
    (7, 44, 10, 7, 43, 11),
    (7, 44, 10, 7, 43, 11),
    (7, 42, 13, -4, 41, 17),
]
