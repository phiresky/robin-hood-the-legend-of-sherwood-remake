"""Reconstruct grips during the recoil, extraction and release of an arrow."""

import numpy as np
from scipy.spatial.transform import Rotation

from batches import height
from motion_robin import _cloud, _register
from refine_guards import hull, refine, setup
from repair_cast import tracks_for
from repair_robin import _pose, _reach, _unit

SWORD = "ExtractingArrowSword"
BOW = "ExtractingArrowBow"


def select(bank, actions):
    chosen = set()
    refs = ()
    if bank == "RobinHood":
        chosen.update(("ExtractingArrowUpright", "ExtractingArrowCrouched"))
    if bank in ("RobinHood", "RobinTown"):
        chosen.add(BOW)
    if bank in (
        "RobinHood",
        "WillScarlet",
        "Scatlock",
        "Guisbourne",
    ) or bank.startswith(("Soldier A", "Archer")):
        chosen.add(SWORD)
    if bank.startswith("Archer"):
        refs = (BOW,)
    return chosen & actions, repair, refs


def repair(bank, clip, actor, tracks, original):
    if bank.startswith("Archer"):
        # The hit and extraction are the same in these two poses. Only the
        # final steps back into the ready position differ.
        reference = next(c for c in actor.a.animations if c.name == BOW)
        for key, values in tracks_for(actor, reference).items():
            if key in tracks:
                tracks[key][:9] = values[:9]
        return

    px = height(bank) / np.ptp(actor.skin(actor.transforms())[:, 1])
    if not bank.startswith("Robin"):
        for k in range(len(clip.extras["frames"])):
            if bank == "Scatlock":
                _axe(actor, tracks, k, px)
            elif bank.startswith("Soldier A"):
                _shield(actor, tracks, k, px)
            target = hull(bank, clip.name, k)
            if target:
                refine(actor, tracks, k, px, target, False, False, preserve_hands=True)
        return

    data = setup(actor)
    sword = clip.name == SWORD
    for k in range(len(clip.extras["frames"])):
        body, line = _cloud(bank, clip.extras["actionId"], k)
        if len(body) < 100:
            continue
        _register(actor, tracks, k, body, data, px, False)
        pose = actor.transforms({key: v[k] for key, v in tracks.items()})
        world = {node.name: pose[i] for i, node in enumerate(actor.nodes)}
        if line is not None and bank == "RobinHood":
            center, axis = line
            center = center / px
            old = Rotation.from_quat(original["Staff", "rotation"][k]).as_matrix()[:, 1]
            if old @ axis < 0:
                axis = -axis
            if sword:
                # The shaft stays in the left hand during extraction.
                offset = np.clip(
                    (world["LeftHand"][:3, 3] - center) @ axis, -0.42, 0.42
                )
                palm = _reach("Left", center + axis * offset, world, tracks, k)
                center = palm - axis * offset
                if k == 8:
                    _reach("Right", center - 0.29 * axis, world, tracks, k)
            _pose(tracks, "Staff", k, center, axis)
        if clip.name == BOW:
            bow = tracks["Bow", "translation"][k]
            old = bow.copy()
            goal = np.array(_BOW_GRIP[k]) / px
            grip = _reach("Left", goal, world, tracks, k)
            for prop in (
                "Bow",
                "Top string",
                "Bottom string",
                "Upper string",
                "Lower string",
            ):
                if (prop, "translation") in tracks:
                    tracks[prop, "translation"][k] += grip - old
        if sword and k in (0, 1, 2, 3, 4, 5):
            goal = np.array(_RIGHT[k]) / px
            _reach("Right", goal, world, tracks, k)
        if k in (6, 7) and clip.name in (SWORD, BOW):
            tip = original["ExtractionArrow", "translation"][k]
            axis = Rotation.from_quat(
                original["ExtractionArrow", "rotation"][k]
            ).as_matrix()[:, 1]
            tail = tip - 17.5 * axis / px
            hand = _reach("Right", tip - 4 * axis / px, world, tracks, k)
            axis = _unit(hand - tail)
            _pose(tracks, "ExtractionArrow", k, hand + 4 * axis / px, axis)


# Front and side grip locations while the left forearm carries the bow.
_BOW_GRIP = [
    (9, 29, 14),
    (-8, 26, 8),
    (-9, 27, 6),
    (-8, 26, 8),
    (9, 29, 14),
    (6, 28, 16),
    (5, 26, 16),
    (4, 26, 16),
    (3, 28, 16),
    (-1, 30, 18),
]
_RIGHT = [
    (-9, 33, 8),
    (-8, 28, -10),
    (-13, 24, -13),
    (-8, 28, -10),
    (-9, 33, 8),
    (3, 41, 11),
]

# Axe blade and haft measurements from the two side views and the front.
_AXE = [
    (-15, 39, -13, 7, 25, -20),
    (-16, 44, -7, 19, 27, 0),
    (-14, 46, -4, 21, 32, 14),
    (-16, 44, -7, 19, 27, 0),
    (-19, 36, 2, 17, 14, 18),
    (-20, 42, 8, 20, 27, 10),
    (-21, 42, 5, 10, 29, -6),
    (-25, 39, -2, -8, 28, -14),
    (-17, 32, 0, -27, 27, 0),
    (-23, 41, -1, -19, 33, 0),
]


def _axe(actor, tracks, k, px):
    from refine_robin import _world
    from repair_mounted import _put

    tip, axis = np.array(_AXE[k], float).reshape(2, 3)
    axis = _unit(axis)
    edge = _unit(np.cross(axis, [1, 0, 0]))
    world = _world(actor, tracks, k)
    goal = tip - 10 * axis
    grip = _reach("Right", goal / px, world, tracks, k)
    _put(
        tracks,
        k,
        "Axe",
        grip - 11 * axis / px,
        np.stack([edge, axis, np.cross(edge, axis)], 1),
    )
    if k in (4, 5, 6):
        goal = np.array([[-7, 39, 9], [-6, 40, 12], [10, 47, 14]][k - 4], float)
        hand = _reach("Left", goal / px, world, tracks, k)
        if k in (5, 6):
            axis = _unit(hand - tracks["ExtractionArrow", "translation"][k])
            _pose(tracks, "ExtractionArrow", k, hand + 0.12 * axis, axis)
    if k >= 8:
        _reach("Left", grip - 16 * axis / px, world, tracks, k)


# Shield tucked against the upper arm, then swept up over the head.
_SHIELD = [
    (15, 33, -7, 100, -4, 14),
    (11, 30, 1, 65, -3, 19),
    (8, 31, 9, 36, -4, 20),
    (-9, 29, 12, 12, -4, -27),
    (1, 35, 13, 68, -20, 16),
    (15, 42, 8, 52, -72, 10),
    (13, 39, 12, 48, -49, 25),
    (9, 35, 12, 40, -11, 28),
]
_SWORD = [
    (-12, 35, 11, 6, 18, 4),
    (-15, 31, 4, 16, 5, 14),
    (-17, 31, 5, 12, 1, 14),
    (-17, 24, 6, 2, -8, 17),
    (-12, 20, 6, 1, -7, 17),
    (-11, 20, 11, 1, -4, 17),
    (-9, 24, 17, 7, 4, 16),
    (-10, 29, 18, 8, 12, 13),
]


def _shield(actor, tracks, k, px):
    from refine_robin import _world

    world = _world(actor, tracks, k)
    center, angles = np.array(_SHIELD[k], float).reshape(2, 3)
    q = Rotation.from_euler("YXZ", angles, degrees=True)
    hand = _reach("Left", center / px + q.apply([0, 0.076, -0.073]), world, tracks, k)
    tracks["Shield", "translation"][k] = hand - q.apply([0, 0.076, -0.073])
    tracks["Shield", "rotation"][k] = q.as_quat()
    grip, axis = np.array(_SWORD[k], float).reshape(2, 3)
    hand = _reach("Right", grip / px, world, tracks, k)
    _pose(tracks, "Sword", k, hand, _unit(axis))
