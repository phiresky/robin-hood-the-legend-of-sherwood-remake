"""Preserve push-off and two-handed carries across locomotion loop boundaries."""

import numpy as np

from armfit import unit
from motion_axe import _seat
from refine_guards import hull, refine
from repair_mounted import _dimensions, _hand, _put
from revisit_ranged import legs


def select(bank, actions):
    enabled = {
        "Scatlock": {"WalkingStairs"},
        "MerryManB": {"StrafingRightSword", "StrafingLeftSword"},
        "LittleJohn": {"RunningUpright"},
        "RobinHood": {"RunningUpright"},
        "MerryManC": {"RunningUpright"},
    }
    return actions & enabled.get(bank, set()), repair, ()


def repair(bank, clip, actor, tracks, original):
    bind, h, px = _dimensions(actor, bank)
    for k in range(len(clip.extras["frames"])):
        world = actor.transforms({key: v[k] for key, v in tracks.items()})
        if clip.name == "RunningUpright":
            # The heel leaves the ground across the cut. Distribute the
            # extra backward travel over the adjacent steps instead of
            # pinning the foot or duplicating the first key.
            shift = {"LittleJohn": 4.6, "RobinHood": 2.1, "MerryManC": 3.1}[bank]
            target = hull(bank, clip.name, k)
            if target:
                refine(actor, tracks, k, px, target, False, False, preserve_hands=True)
            _stride(actor, tracks, k, world, px, shift)
            continue
        axe = bank == "Scatlock"
        if axe:
            axis = unit(np.array([-0.83, 0.56, 0.05]))
            center = np.array([-13, 45, 14]) + [0, np.cos(k * np.pi / 3), 0] - 21 * axis
            holds = (12, 28)
            prop = "Axe"
        else:
            phase = k if clip.name == "StrafingRightSword" else 5 - k
            center = np.array([5, (27, 29, 30, 27, 25, 26)[phase], 6])
            axis = unit(np.array([-0.10, -0.04, 1]))
            holds = (15, 29)
            prop = "Pole"
        edge = unit(np.array([0, 1, 0]) - axis[1] * axis)
        _put(
            tracks,
            k,
            prop,
            center / px,
            np.stack([edge, axis, np.cross(edge, axis)], 1),
        )
        for side, offset in zip(("Right", "Left"), holds):
            _hand(
                actor,
                bind,
                world,
                h,
                tracks,
                k,
                side,
                (center + (21 - offset) * axis) / px,
            )
        # Both solvers operate on a straight haft. Share its tracks under
        # their expected names without adding any nodes to the model.
        temp = dict(tracks)
        for path in ("translation", "rotation", "scale"):
            temp["Pole", path] = temp["Axe", path] = tracks[prop, path]
        target = hull(bank, clip.name, k)
        if target:
            refine(actor, temp, k, px, target, False, False)
        _seat(actor, temp, k, px, holds)
        _stride(actor, tracks, k, world, px, 0)


def _stride(actor, tracks, k, world, px, shift):
    """Restore planted ankle positions after the torso fit."""
    targets = []
    for side in ("Left", "Right"):
        hip, knee, ankle = [
            world[actor.names[side + j], :3, 3] for j in ("UpLeg", "Leg", "Foot")
        ]
        goal = ankle.copy()
        if k % 8 <= 2 and side == ("Left" if k < 8 else "Right"):
            goal[2] += shift * (1, 0.48, 0.14)[k % 8] / px
        targets.append((32 * goal, knee - hip))
    legs(
        actor,
        tracks,
        k,
        actor.transforms({key: v[k] for key, v in tracks.items()}),
        targets,
    )
