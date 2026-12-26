"""Refit town Robin and outlaw low guards in the native anchor space."""

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import align, unit
from motion_robin import _cloud, _register
from refine_guards import setup
from refine_merry import orientation, reach, world_at
from repair_merry import palm
from repair_mounted import _dimensions

# Hilt xyz and blade direction from opposing side and front projections.
# Duplicates are deliberate holds at full extension and during the high hop.
_TOWN = (-4, 31, 20, 1, 6, 10)
_BUCKLER = (-9, 29, 17, 0, 9, 3)
SWORDS = {
    "RobinTown": {
        "StrikingStraightSword": [
            _TOWN,
            (-1, 26, 12, 2, 7, 10),
            *[(-1, 34, 34, 0, 0, 10)] * 2,
            (-1, 32, 23, 1, 3, 10),
        ],
        "StrikingStraightStrongSword": [
            _TOWN,
            (-2, 28, 14, 0, 6, 10),
            (2, 26, 6, 1, 5, 10),
            (-1, 30, 22, 0, 2, 10),
            *[(-1, 41, 38, 0, 0, 10)] * 2,
            (-2, 34, 25, 1, 4, 10),
        ],
        "ParryingLowLeftSmalltalk": [
            _TOWN,
            (-3, 30, 18, 8, 2, 9),
            (-4, 28, 18, 9, -3, 6),
            *[(-4, 24, 12, 4, -7, 7)] * 2,
            (-6, 30, 16, 6, 0, 9),
        ],
        "ParryingLowSword": [
            (2, 44, 10, 9, 2, -9),
            (-2, 42, 16, 7, 6, -6),
            (-3, 37, 19, 0, 10, 1),
            *[(-3, 39, 22, -4, 8, 9)] * 2,
            (-6, 41, 21, -4, 8, 9),
            _TOWN,
        ],
    },
    "MerryManA": {
        "StrikingLowLeftSmalltalk": [
            _BUCKLER,
            (4, 28, 14, 7, 7, -4),
            (3, 23, 20, 7, 8, 1),
            *[(-3, 11, 26, 1, 3, 10)] * 2,
            (-5, 21, 19, 3, 8, 9),
        ],
        "StrikingLowRightSmalltalk": [
            _BUCKLER,
            (-14, 32, 16, -4, 9, -2),
            (-10, 22, 23, -6, 5, 6),
            *[(-3, 14, 27, 0, 3, 10)] * 2,
            (-5, 22, 20, 2, 7, 9),
        ],
        "StrikingStraightSword": [
            _BUCKLER,
            (-6, 25, 13, 6, 9, 6),
            *[(-3, 26, 28, 0, -1, 10)] * 2,
            (-5, 24, 21, 2, 8, 8),
        ],
    },
}
ACTIONS = {
    "RobinTown": set(SWORDS["RobinTown"]) | {"Rolling"},
    "MerryManA": set(SWORDS["MerryManA"]),
    "MerryManB": {"ParryingLowSword"},
    "MerryManBow": {"Menacing"},
}


def select(bank, actions):
    return actions & ACTIONS.get(bank, set()), repair, ()


# On the tucked roll the scabbard swings away from the floor. The bow
# rotates across the back in the same four phases, with both strings
# transformed about the handle to keep the nocks attached.
_ROLL = (
    ((-3, 0, 10), (15, 13, -5), (0, 13, -11)),
    ((-1, 3, 10), (13, -4, -15), (0, 4, 2)),
    ((-2, 1, -10), (15, -12, 4), (0, 15, 11)),
    ((-2, -4, -10), (16, -1, 12), (0, 22, 1)),
)


def _pivot(tracks, k, name, parts, axis, center):
    root = tracks[name, "translation"][k].copy()
    old = Rotation.from_quat(tracks[name, "rotation"][k])
    turn = Rotation.from_matrix(
        align(old.apply([0, 1, 0]), unit(np.array(axis, dtype=float)))
    )
    for prop in parts:
        pos = tracks[prop, "translation"]
        rot = tracks[prop, "rotation"]
        pos[k] = turn.apply(pos[k] - root) + center
        rot[k] = (turn * Rotation.from_quat(rot[k])).as_quat()


def _roll(tracks, k, px):
    sheath, axis, handle = _ROLL[k]
    _pivot(
        tracks,
        k,
        "Scabbard",
        ["Scabbard", "Sword"],
        -np.array(sheath),
        tracks["Scabbard", "translation"][k].copy(),
    )
    _pivot(
        tracks,
        k,
        "Bow",
        ["Bow", "Lower string", "Upper string"],
        axis,
        np.array(handle) / px,
    )
    _pivot(tracks, k, "Quiver", ["Quiver"], axis, (np.array(handle) + [0, 2, 0]) / px)


def repair(bank, clip, actor, tracks, original):
    bind, h, px = _dimensions(actor, bank)
    data = setup(actor)
    sword = SWORDS.get(bank, {}).get(clip.name)
    rolling = clip.name == "Rolling"
    for k in range(len(clip.extras["frames"])):
        body, _ = _cloud(bank, clip.extras["actionId"], k)
        if len(body) < 100:
            raise ValueError(f"{bank}/{clip.name}: empty body at {k}")
        before = world_at(actor, tracks, k)
        _register(actor, tracks, k, body, data, px, True)
        pose = world_at(actor, tracks, k)
        if rolling:
            floor = np.percentile(actor.skin(pose)[:, 1], 1)
            tracks["Hips", "translation"][k, 1] -= min(floor, 0.0) * 100
            pose = world_at(actor, tracks, k)

        def follow(bone, names, k=k, before=before, pose=pose):
            j = actor.names[bone]
            change = pose[j] @ np.linalg.inv(before[j])
            turn = Rotation.from_matrix(change[:3, :3])
            for name in names:
                if (name, "translation") not in tracks:
                    continue
                q = tracks[name, "rotation"]
                p = tracks[name, "translation"]
                p[k] = turn.apply(p[k]) + change[:3, 3]
                q[k] = (turn * Rotation.from_quat(q[k])).as_quat()

        follow("Hips", ["Scabbard"] + (["Sword"] if rolling else []))
        follow(
            "Spine02",
            ["Quiver"]
            + (
                [] if bank == "MerryManBow" else ["Bow", "Upper string", "Lower string"]
            ),
        )
        if rolling:
            _roll(tracks, k, px)
        if sword:
            target = np.array(sword[k][:3]) / px
            axis = unit(np.array(sword[k][3:], float))
            reach(actor, pose, bind, tracks, k, "Right", target, h)
            grip = palm(actor, world_at(actor, tracks, k), "Right", h)
            tracks["Sword", "translation"][k] = grip
            tracks["Sword", "rotation"][k] = orientation(
                unit(target + axis * 21 / px - grip)
            ).as_quat()
            if bank == "MerryManA":
                tracks["Shield", "translation"][k] = palm(actor, pose, "Left", h)
        elif bank == "MerryManB":
            axis = Rotation.from_quat(tracks["Pole", "rotation"][k]).apply(
                [0.0, 1.0, 0.0]
            )
            p = tracks["Pole", "translation"][k]
            for side in ["Left", "Right"]:
                offset = (palm(actor, before, side, h) - p) @ axis
                reach(actor, pose, bind, tracks, k, side, p + axis * offset, h)
        elif bank == "MerryManBow":
            reach(
                actor,
                pose,
                bind,
                tracks,
                k,
                "Right",
                tracks["Bow", "translation"][k],
                h,
            )
