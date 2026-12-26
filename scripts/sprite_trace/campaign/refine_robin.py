"""Refine Robin's bow, string and grip with measured multi-view bow curves."""

import numpy as np
from scipy.spatial.transform import Rotation as Rot

from repair_robin import _pose, _reach, _swing, _unit

# Grip xyz in native pixels, bow Euler xyz in degrees, half-height, limb
# deflection and nock distance in pixels. Fit by projecting the parabolic
# limbs and two string segments into all 16 views of each pose.
_LOAD = [
    (-3.5, 30.5, 19, 7, -2, 45, 21, 7, 7),
    (-3, 32, 21, 6, 1, 39, 21, 7, 7),
    (-3, 35, 23, 3, 4, 31, 20, 7, 8),
    (-2.5, 39.5, 27.5, -1, 6, 19, 20.4, 8.2, 17.5),
]
_AIM = [
    (-2.3, 43, 30, 1.5, 5, 11, 19.4, 9.6, 22),
    (-2.2, 48.5, 29.4, -17, 6, 6, 19.3, 9.6, 22.4),
    (-2.5, 53.6, 27.8, -30, 7, 7, 19.2, 9.6, 22.5),
]
_RELEASE = [
    [(-2.8, 43, 30, 1, 0, 11, 20.7, 8.8, 16.7), (-2.7, 43, 29.8, 1, 0, 12, 21.2, 7, 7)],
    [
        (-2.8, 53.3, 27.8, -30, 4, 8, 20.5, 8.6, 16.3),
        (-3, 53, 28, -30, 0, 11, 21, 7, 7),
    ],
]


def _sample(action, k, n, town):
    anon = action.endswith("Anonymous")
    a = action.removesuffix("Anonymous")
    low = _LOAD.copy()
    if town:
        low[:3] = [
            (-3, 31, 19, -16, -11, 54, 21, 7, 7),
            (-3, 33, 21, -11, -8, 46, 21, 7, 7),
            (-3, 36, 23, -8, 0, 38, 20, 7, 8),
        ]
    if anon:
        low[:3] = [
            (-3, 32, 13, -8, -10, 42, 21, 7, 7),
            (-3, 35, 16, -7, -7, 34, 21, 7, 7),
            (-4, 39, 20, -7, 0, 26, 21, 7, 8),
        ]
    if a.startswith("AimingWithBow"):
        return _AIM[-1 if a.endswith("Up") else 0], True
    if a.startswith("ShootingWithBow"):
        high = a.endswith("Up")
        if k == 0:
            return _AIM[-1 if high else 0], True
        if k <= 2:
            return _RELEASE[high][k - 1], False
        return low[0 if k == n - 1 else 2], False
    if a == "TransitionRaisingBow":
        return _AIM[k], True
    if a == "TransitionLoweringBow":
        return _AIM[n - k - 1], True
    if a == "TransitionLoadingBow":
        return ([low[0], low[0], low[0], *low[1:], _AIM[0]][k], k >= 4)
    if a == "TransitionUnloadBow":
        return [low[3], low[1], low[0], low[0], low[0]][k], k == 0
    if a in ("TransitionEquipBow", "TransitionUnequipBow"):
        step = n - 1 - k if a == "TransitionEquipBow" else k
        if step == 0:
            return low[0], False
        if not anon and step in (1, 2, 3):
            return [
                None,
                (-5, 33, 16, -7, -3, 42, 21, 7, 7),
                (-8, 37, 12, -2, 9, 23, 21, 7, 7),
                (-7, 43, 9, 6, 24, 2, 21, 7, 7),
            ][step], False
    return None


def _world(actor, tracks, k):
    M = actor.transforms({key: t[k] for key, t in tracks.items()})
    return {node.name: M[i] for i, node in enumerate(actor.nodes)}


def _turn(world, tracks, k, node, parent, delta):
    R = world[parent][:3, :3]
    tracks[node, "rotation"][k] = Rot.from_matrix(
        np.linalg.solve(R, delta @ world[node][:3, :3])
    ).as_quat()


def _extend(actor, tracks, k, world, goal):
    # Protract the bow shoulder without moving the feet. Carry attached
    # equipment through the same rotation while the head keeps its aim.
    amount = np.clip((goal[2] - 0.69) / 0.2, 0, 1)
    if amount > 0:
        lean = Rot.from_euler("x", 10 * amount, degrees=True).as_matrix()
        _turn(world, tracks, k, "Spine02", "Hips", lean)
        pivot = world["Spine02"][:3, 3]
        for prop in ("Staff", "Quiver"):
            if (prop, "translation") in tracks:
                pos = tracks[prop, "translation"][k]
                pos[:] = pivot + lean @ (pos - pivot)
                tracks[prop, "rotation"][k] = (
                    Rot.from_matrix(lean) * Rot.from_quat(tracks[prop, "rotation"][k])
                ).as_quat()
        world = _world(actor, tracks, k)
        _turn(world, tracks, k, "neck", "Spine", lean.T)
    clavicle = world["LeftShoulder"][:3, 3]
    arm = world["LeftArm"][:3, 3]
    R = _swing(arm - clavicle, goal - clavicle)
    v = Rot.from_matrix(R).as_rotvec()
    _turn(
        world,
        tracks,
        k,
        "LeftShoulder",
        "Spine",
        Rot.from_rotvec(v * min(1, 0.55 / max(1e-8, np.linalg.norm(v)))).as_matrix(),
    )
    return _world(actor, tracks, k)


def _segment(tracks, name, k, start, end, length):
    tracks[name, "translation"][k] = start
    tracks[name, "rotation"][k] = Rot.from_matrix(
        _swing([0, 1, 0], end - start)
    ).as_quat()
    # Native-resolution strings otherwise fall below a single raster sample.
    radius = 1.85 if name.endswith("string") else 1
    tracks[name, "scale"][k] = [radius, np.linalg.norm(end - start) / length, radius]


def _bow(actor, tracks, k, sample, hold, town, anon):
    p = np.asarray(sample[:3]) / 32
    if anon and p[2] > 0.7:
        p += np.array([-3, -1, -6]) / 32
    height = 1.79 if town else 1.8285756
    half, depth, draw = np.asarray(sample[6:]) / 32
    rotation = Rot.from_euler("xyz", sample[3:6], degrees=True)
    _, up, aim = rotation.as_matrix().T
    world = _extend(actor, tracks, k, _world(actor, tracks, k), p)
    grip = _reach("Left", p, world, tracks, k)
    nock = grip - draw * aim
    if hold:
        nock = _reach("Right", nock, world, tracks, k)
    tracks["Bow", "translation"][k] = grip
    tracks["Bow", "rotation"][k] = rotation.as_quat()
    tracks["Bow", "scale"][k] = [
        1,
        half / height / (0.356 if town else 0.34),
        depth / height / (0.129 if town else 0.13),
    ]
    names = (
        ("Upper string", "Lower string") if town else ("Top string", "Bottom string")
    )
    for sign, name in zip((1, -1), names):
        tip = grip + sign * half * up - depth * aim
        _segment(tracks, name, k, tip, nock, height)
    if ("Arrow", "translation") in tracks:
        if hold:
            _segment(tracks, "Arrow", k, nock, grip + 0.11 * _unit(grip - nock), height)
        else:
            tracks["Arrow", "scale"][k] = 0


def _stow(actor, tracks, k, step, town, anon):
    names = (
        ("Upper string", "Lower string") if town else ("Top string", "Bottom string")
    )
    if anon or not town:
        # The hooded figure conceals the bow until reaching forward. The
        # woodland rig already has a separate static bow on its back.
        if (anon and step >= 5) or (not town and step >= 6):
            for name in ("Bow", *names):
                tracks[name, "scale"][k] = 0
        return
    if step < 4:
        return
    world = _world(actor, tracks, k)
    spine = world["Spine"]
    # Measured in the same rig's WaitingUpright spine space (centimeters).
    pos = (spine @ np.array([4.07, -15.94, -34.64, 1]))[:3]
    R = Rot.from_matrix(spine[:3, :3]) * Rot.from_euler(
        "xyz", [179.63, -0.99, 152.79], degrees=True
    )
    if step in (4, 5):
        # Swing around the left shoulder instead of through the chest.
        target = (
            np.array([0.30, 0.98, 0.08]) if step == 4 else np.array([0.20, 1.30, -0.20])
        )
        pos = _reach("Left", target, world, tracks, k)
        R = Rot.from_euler(
            "xyz", [5, 83, -8] if step == 4 else [12, 145, -20], degrees=True
        )
    tracks["Bow", "rotation"][k] = R.as_quat()
    tracks["Bow", "translation"][k] = pos
    _, up, aim = R.as_matrix().T
    center = pos - 0.129 * 1.79 * aim
    for sign, name in zip((1, -1), names):
        _segment(tracks, name, k, center + sign * 0.356 * 1.79 * up, center, 1.79)


def _draw(action, actor, tracks):
    # Both profiles call the transition Sword. Only Town draws steel.
    # Side and rear projections show the point trailing the hilt until
    # the last two frames, even when the raised wrist hides it in front.
    n = len(tracks["Sword", "translation"]) - 1
    for step, xyz, axis in [
        (4, [8, 36, 19], [0, -0.55, -0.84]),
        (5, [9, 50, 21], [-0.06, -0.48, -0.88]),
        (6, [5, 46, 26], [0.94, 0.31, 0.16]),
    ]:
        k = step if action == "TransitionRaisingSword" else n - 1 - step
        target = np.array(xyz) / 32
        world = _world(actor, tracks, k)
        pivot = world["RightShoulder"][:3, 3]
        reach = _swing(world["RightArm"][:3, 3] - pivot, target - pivot)
        vec = Rot.from_matrix(reach).as_rotvec()
        _turn(
            world,
            tracks,
            k,
            "RightShoulder",
            "Spine",
            Rot.from_rotvec(
                vec * min(1, 0.75 / max(np.linalg.norm(vec), 1e-8))
            ).as_matrix(),
        )
        world = _world(actor, tracks, k)
        grip = _reach("Right", target, world, tracks, k)
        _pose(tracks, "Sword", k, grip, axis)


def repair(bank, action, actor, tracks):
    if bank == "RobinTown" and action in (
        "TransitionRaisingSword",
        "TransitionLoweringSword",
    ):
        _draw(action, actor, tracks)
        return
    if ("Bow", "translation") not in tracks or "Bow" not in action:
        return
    town = bank == "RobinTown"
    n = len(tracks["Bow", "translation"]) - 1
    for k in range(n):
        sample = _sample(action, k, n, town)
        if not sample and action.startswith(
            ("TransitionEquipBow", "TransitionUnequipBow")
        ):
            _stow(
                actor,
                tracks,
                k,
                n - 1 - k if action.startswith("TransitionEquipBow") else k,
                town,
                action.endswith("Anonymous"),
            )
        if sample:
            _bow(actor, tracks, k, *sample, town, action.endswith("Anonymous"))
