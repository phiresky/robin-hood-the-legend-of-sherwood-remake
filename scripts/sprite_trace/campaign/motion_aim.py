"""Refit the planted bow stance and join both string limbs at the drawing hand."""

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import align
from motion_robin import _cloud, _register
from refine_guards import setup
from refine_robin import _sample, _segment
from repair_civilians import _prepare
from repair_robin import _pose, _reach, _unit
from revisit_ranged import legs

LOAD = "TransitionLoadingBow"
UNLOAD = "TransitionUnloadBow"
EQUIP = "TransitionEquipBow"
STOW = "TransitionUnequipBow"
ACTIONS = {
    LOAD,
    UNLOAD,
    EQUIP,
    STOW,
    "TransitionRaisingBow",
    "TransitionLoweringBow",
    "AimingWithBow",
    "AimingWithBowUp",
    "ShootingWithBow",
    "ShootingWithBowUp",
}


def select(bank, actions):
    enabled = bank in ("RobinHood", "RobinTown", "MerryManA")
    return actions & ACTIONS if enabled else set(), repair, ()


def _arrow(tracks, name, k, start, tip):
    # The woodland arrow's pivot is its point, both other rigs use the nock.
    v = tip - start
    _pose(tracks, name, k, tip if name == "ExtractionArrow" else start, _unit(v))


def _shaft(tracks, key, k, action, grip, aim, nock, palm, scale, hold):
    if hold:
        _arrow(tracks, key, k, nock, nock + _unit(grip - nock) * 26 / scale)
    elif action == LOAD and k in (2, 3) or action == UNLOAD and k == 1:
        direction = np.array([-0.1, -0.9, 0.45]) if k == 2 else aim
        _arrow(tracks, key, k, palm, palm + 26 * _unit(direction) / scale)
    else:
        tracks[key, "scale"][k] = 0


# The shield bearer carries his bow upright even before drawing.
# Side views show the grip raised in two steps to meet the arrow.
_UPRIGHT = (
    (-2, 28.5, 15, 7, -4, 4, 19, 6, 6),
    (-2, 30, 16, 6, -3, 3, 19, 6, 6),
    (-2, 32, 18, 4, 0, 3, 19, 6, 6),
    (-2.5, 35, 25, -1, 6, 7, 19, 7.8, 17),
)


def _profile(bank, action, k, n):
    sample = _sample(action, k, n, bank != "RobinHood")
    if bank != "MerryManA" or sample is None:
        return sample
    if action == LOAD and k < 6:
        return _UPRIGHT[max(0, k - 2)], sample[1]
    if action == UNLOAD:
        return _UPRIGHT[(3, 1, 0, 0, 0)[k]], sample[1]
    if (
        (action == EQUIP or action.startswith("Shooting"))
        and k == n - 1
        or action == STOW
        and k == 0
    ):
        return _UPRIGHT[0], sample[1]
    return sample


def _draw(bank, tracks, k, action, world, sample, hold, zoom, strings, arrow):
    point = np.array(sample[:3]) / zoom
    rotation = Rotation.from_euler("xyz", sample[3:6], degrees=True)
    _, up, aim = rotation.as_matrix().T
    half, depth, draw = np.array(sample[6:]) / zoom
    grip = _reach("Left", point, world, tracks, k)
    nock = grip - draw * aim
    if hold:
        nock = _reach("Right", nock, world, tracks, k)
    tracks["Bow", "translation"][k] = grip
    tracks["Bow", "rotation"][k] = rotation.as_quat()
    size = {"RobinHood": 1.8285756, "RobinTown": 1.79, "MerryManA": 1.76}[bank]
    height = 0.34 if bank == "RobinHood" else 0.356
    depth_ratio = 0.13 if bank == "RobinHood" else 0.129
    tracks["Bow", "scale"][k] = [1, half / size / height, depth / size / depth_ratio]
    for sign, name in zip((1, -1), strings, strict=True):
        _segment(tracks, name, k, grip + sign * half * up - depth * aim, nock, size)
    if arrow:
        wrist = world["RightHand"][:3, 3]
        palm = wrist + 0.05 * _unit(wrist - world["RightForeArm"][:3, 3])
        _shaft(tracks, arrow, k, action, grip, aim, nock, palm, zoom, hold)


def _plant(actor, tracks, k, after, zoom, bank):
    # The bow stance spans the loading, aiming and release clips. Triangulated
    # ankle and toe positions stay fixed as the hips turn into the shot.
    targets = []
    ankle_y = {
        "RobinHood": (5.0, 3.7),
        "RobinTown": (4.7, 4.7),
        "MerryManA": (4.3, 3.8),
    }[bank]
    for side, ankle, toe in (
        ("Left", (-2.8, ankle_y[0], 11), (-5, 1, 13)),
        ("Right", (3.1, ankle_y[1], -9), (0.2, 1, -11)),
    ):
        hip, knee, foot = [
            after[actor.names[side + name]] for name in ("UpLeg", "Leg", "Foot")
        ]
        pole = knee[:3, 3] - 0.5 * (hip[:3, 3] + foot[:3, 3])
        delta = after[actor.names[side + "ToeBase"], :3, 3] - foot[:3, 3]
        foot[:3, :3] = align(delta, np.subtract(toe, ankle)) @ foot[:3, :3]
        targets.append((np.array(ankle) * 32 / zoom, pole))
    legs(actor, tracks, k, after, targets)


def repair(bank, clip, actor, tracks, original):
    zoom = _prepare(actor, bank)[2]
    data = setup(actor)
    n = len(clip.extras["frames"])
    woodland = bank == "RobinHood"
    strings = (
        ("Top string", "Bottom string")
        if woodland
        else ("Upper string", "Lower string")
    )
    arrow = None
    if clip.name not in (EQUIP, STOW):
        arrow = "ExtractionArrow" if woodland else "Arrow"
        mesh = actor.a.meshes[actor.nodes[actor.names[arrow]].mesh]
        length = np.ptp(actor.get(mesh.primitives[0].attributes.POSITION)[:, 1])
        tracks[arrow, "rotation"] = np.tile(
            np.array([0, 0, 0, 1], dtype="f"), (n + 1, 1)
        )
        tracks[arrow, "translation"] = np.zeros((n + 1, 3), dtype="f")
        tracks[arrow, "scale"] = np.tile(
            np.array([1, 26 / zoom / length, 1], dtype="f"), (n + 1, 1)
        )
    for k in range(n):
        body, line = _cloud(bank, clip.extras["actionId"], k)
        if len(body) < 100:
            raise ValueError(f"{bank}/{clip.name}/{k}: insufficient body support")
        before = actor.transforms({key: v[k] for key, v in tracks.items()})
        _register(actor, tracks, k, body, data, zoom, False)
        after = actor.transforms({key: v[k] for key, v in tracks.items()})
        if (
            clip.name not in (EQUIP, STOW)
            or (clip.name == EQUIP and k == n - 1)
            or (clip.name == STOW and k == 0)
        ):
            _plant(actor, tracks, k, after, zoom, bank)
        world = {node.name: after[i] for i, node in enumerate(actor.nodes)}
        if woodland and line is not None:
            center, axis = line
            if axis[1] < 0:
                axis = -axis
            _pose(tracks, "Staff", k, center / zoom, axis)
        for name in ("Shield", "Sword", "Scabbard", "Quiver"):
            if (name, "translation") in tracks:
                j = actor.names["Spine02" if name in ("Quiver", "Shield") else "Hips"]
                tracks[name, "translation"][k] += after[j, :3, 3] - before[j, :3, 3]
        if not woodland:
            # Turn the sheathed sword back along the belt when Robin opens
            # his shoulder. Preserve the hilt's offset in the scabbard.
            t = (
                (k if clip.name == EQUIP else n - 1 - k)
                if clip.name in (EQUIP, STOW)
                else n
            )
            weight = (
                np.clip((t - (n - 5)) / 3, 0.0, 1.0)
                if clip.name in (EQUIP, STOW)
                else 1.0
            )
            scabbard = tracks["Scabbard", "translation"][k].copy()
            hip = world["Hips"][:3, 3]
            base = scabbard + weight * (hip + np.array([5, 1, 1]) / zoom - scabbard)
            old = Rotation.from_quat(tracks["Scabbard", "rotation"][k]).as_matrix()[
                :, 1
            ]
            turn = Rotation.from_rotvec(
                weight
                * Rotation.from_matrix(
                    align(old, np.array([-0.10, 0.82, 0.57]))
                ).as_rotvec()
            )
            for name in ("Sword", "Scabbard"):
                tracks[name, "translation"][k] = base + turn.apply(
                    tracks[name, "translation"][k] - scabbard
                )
                q = tracks[name, "rotation"][k]
                q[:] = (turn * Rotation.from_quat(q)).as_quat()
        sample = _profile(bank, clip.name, k, n)
        if sample:
            _draw(bank, tracks, k, clip.name, world, *sample, zoom, strings, arrow)
        elif tracks["Bow", "scale"][k].any():
            j = actor.names["LeftHand"]
            for name in ("Bow", *strings):
                tracks[name, "translation"][k] += after[j, :3, 3] - before[j, :3, 3]

    if arrow:
        # When hidden, retain the nearest nock pose. Linear interpolation
        # would otherwise send the shaft to the rig origin during release.
        visible = np.flatnonzero(tracks[arrow, "scale"][:n, 1])
        for k in range(n):
            if k not in visible:
                index = visible[np.abs(visible - k).argmin()]
                for prop in ("rotation", "translation"):
                    tracks[arrow, prop][k] = tracks[arrow, prop][index]
