"""Reconcile repeated crossbow poses and trace Marian's short bow and nock."""

import numpy as np
import precision_turn
from motion_aim import ACTIONS, EQUIP, LOAD, STOW, UNLOAD
from motion_robin import _cloud, _register
from refine_guards import setup
from refine_robin import _segment
from repair_cast import tracks_for
from repair_mounted import _dimensions
from repair_ranged import basis
from repair_robin import _pose, _reach, _unit
from scipy.spatial.transform import Rotation

# Grip, upper limb axis and forward normal from projecting a short parabolic
# stave onto the sixteen silhouettes. All dimensions below are sprite pixels.
_REST = ((-3, 31, 18), (-83, 53, -16), (-20, 0, 98))
_AIM = (
    ((-2.4, 44, 26), (-21, 94, -25), (11, 28, 95)),
    ((-1.4, 47, 25), (-10, 83, -55), (7, 55, 83)),
    ((-1, 52, 23), (-31, 66, -69), (15, 75, 65)),
)
_LOAD = (
    _REST,
    _REST,
    _REST,
    ((-3.6, 33, 19), (-77, 59, -22), (-33, -8, 94)),
    ((-3.6, 37, 20), (-66, 67, -33), (-21, 25, 94)),
    ((-2.4, 41, 24), (-53, 78, -34), (-19, 29, 94)),
    _AIM[0],
)
_EQUIP = (
    ((10, 28, 5), (69, -17, -71), (70, 39, 59)),
    ((1, 32, 12), (83, 52, -10), (-35, 25, 89)),
    ((-2, 37, 14), (64, 69, 34), (16, -55, 82)),
    ((-10, 37, 13), (-12, 97, -22), (-71, 7, 70)),
    ((-9, 34, 11), (-28, 88, -35), (-30, 25, 90)),
    ((-5, 32, 16), (-63, 68, -37), (-51, -1, 86)),
    _REST,
)
_SHOOT = (
    (
        _AIM[0],
        ((-1, 41, 27), (-17, 98, -5), (15, 8, 99)),
        ((-2, 42, 27), (-8, 100, -2), (27, 4, 96)),
        _LOAD[4],
    ),
    (
        _AIM[2],
        ((-1, 51, 24), (-38, 73, -56), (17, 65, 74)),
        ((-1, 52, 24), (-32, 72, -61), (21, 69, 69)),
        _LOAD[4],
    ),
)
_ROBIN = {
    "RobinTown": (
        ((-9, 41, 12), (-31, 82, -49), (2, 52, 86)),
        ((-9, 37, 10), (-49, 82, -29), (3, 35, 94)),
        ((-6, 33, 17), (-53, 80, -28), (-13, 25, 96)),
    ),
    "RobinHood": (
        ((-9, 39, 13), (-37, 84, -39), (9, 45, 89)),
        ((-10, 33, 9), (-19, 97, -15), (62, 24, 74)),
        ((-6, 32, 17), (-58, 81, -8), (-5, 6, 100)),
    ),
}


def select(bank, actions):
    if bank.startswith("Crossbowman"):
        return (
            actions & (ACTIONS - {LOAD, UNLOAD}),
            _stock,
            (LOAD, "TransitionRaisingSword"),
        )
    if bank == "LadyMarian":
        return actions & ACTIONS, _draw, ()
    if bank in _ROBIN:
        return actions & {EQUIP, STOW}, _draw, ()
    return set(), _draw, ()


def _stock(bank, clip, actor, tracks, original):
    # Both shooting heights share the loading endpoint, including the
    # first two held keys. The equip motion rocks through three melee poses.
    equip = clip.name in (EQUIP, STOW)
    ref = "TransitionRaisingSword" if equip else LOAD
    source = tracks_for(actor, next(c for c in actor.a.animations if c.name == ref))
    for k in range(len(clip.extras["frames"])):
        j = abs(k - 2) if equip else 15
        if not equip and k == 3:
            j = 0
        for key in tracks.keys() & source.keys():
            tracks[key][k] = source[key][j]


def _sample(bank, name, k):
    if name in (EQUIP, STOW):
        j = k if name == EQUIP else 8 - k
        if bank in _ROBIN:
            return _ROBIN[bank][j - 6] if 6 <= j <= 8 else None
        return _EQUIP[j - 3] if j >= 3 else None
    if name in (LOAD, UNLOAD):
        return _LOAD[k]
    if name.startswith("Shooting"):
        return _SHOOT[int(name.endswith("Up"))][k]
    if name.startswith("Aiming"):
        return _AIM[-1 if name.endswith("Up") else 0]
    return _AIM[k if name == "TransitionRaisingBow" else 2 - k]


def _draw(bank, clip, actor, tracks, original):
    name = clip.name
    n = len(clip.extras["frames"])
    marian = bank == "LadyMarian"
    _, h, px = _dimensions(actor, bank)
    data = setup(actor)
    arrow = "ExtractionArrow"
    visible = []
    if name not in (EQUIP, STOW):
        tracks[arrow, "rotation"] = np.tile(
            np.array([0, 0, 0, 1], dtype="f"), (n + 1, 1)
        )
        tracks[arrow, "translation"] = np.zeros((n + 1, 3), dtype="f")
        tracks[arrow, "scale"] = np.zeros((n + 1, 3), dtype="f")
    for k in range(n):
        i = (6, 3, 2, 1, 0)[k] if name == UNLOAD else k
        sample = _sample(bank, name, i)
        if sample is None:
            continue
        point, up, normal = sample
        if marian:
            body, _ = _cloud(bank, clip.extras["actionId"], k)
            _register(actor, tracks, k, body, data, px, False)
        pose = actor.transforms({a: v[k] for a, v in tracks.items()})
        world = {node.name: pose[j] for j, node in enumerate(actor.nodes)}
        grip = _reach("Left", np.array(point) / px, world, tracks, k)
        axes = basis(up, normal)
        hold = name not in (EQUIP, STOW) and (
            i >= 4
            if name in (LOAD, UNLOAD)
            else i == 0
            if name.startswith("Shooting")
            else True
        )
        half = (14 if marian else 21) / px
        depth = (5 if marian else 7) / px
        nock = grip - depth * axes[:, 2]
        if hold:
            # The right palm draws the string to the cheek. The shaft travels
            # through the stave grip, independently of the visible bow cant.
            goal = (-5, 42, 6)
            if name in (LOAD, UNLOAD) and i < 6:
                goal = (-5, 38, 12) if i == 4 else (-5, 41, 9)
            nock = _reach("Right", np.array(goal) / px, world, tracks, k)
        if hold or name in (LOAD, UNLOAD) and i in (2, 3):
            start = nock
            direction = _unit(grip - nock)
            if not hold:
                start = _reach(
                    "Right",
                    np.array([0, 54, -3] if i == 2 else [-6, 43, 5]) / px,
                    world,
                    tracks,
                    k,
                )
                direction = (
                    _unit(np.array([0, -1, 0.3])) if i == 2 else _unit(grip - start)
                )
            _pose(tracks, arrow, k, start + 23 * direction / px, direction)
            tracks[arrow, "scale"][k] = [1, 23 / 0.54 / px, 1]
            visible.append(k)
        town = bank == "RobinTown"
        tracks["Bow", "scale"][k] = [
            1,
            half / h / (0.356 if town else 0.34),
            depth / h / (0.129 if town else 0.13),
        ]
        tracks["Bow", "translation"][k] = grip
        tracks["Bow", "rotation"][k] = Rotation.from_matrix(axes).as_quat()
        strings = (
            ("Upper string", "Lower string")
            if town
            else ("Top string", "Bottom string")
        )
        for sign, key in zip((1, -1), strings, strict=True):
            _segment(
                tracks,
                key,
                k,
                grip + sign * half * axes[:, 1] - depth * axes[:, 2],
                nock,
                h,
            )
    if visible:
        for i in set(range(n)) - set(visible):
            for prop in ("translation", "rotation"):
                tracks[arrow, prop][i] = tracks[arrow, prop][
                    min(visible, key=lambda k: abs(i - k))
                ]
    if n > 1:
        precision_turn.repair(bank, clip, actor, tracks, original)
