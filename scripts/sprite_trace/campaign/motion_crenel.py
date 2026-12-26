"""Refit crouches, ledge crossings and impacts in sprite coordinates."""

import numpy as np
from scipy.spatial.transform import Rotation

from fidelity import embedded_frames
from motion_robin import _cloud, _register
from refine_guards import setup
from repair_cast import tracks_for
from repair_civilians import ASSETS, _prepare
from repair_guards import cloud, fit
from repair_ranged import _bow, basis
from repair_robin import _pose, _reach

_WALL = {
    "TransitionClimbingWallUpWaitingCrouched",
    "TransitionWaitingCrouchedClimbingWallDown",
}
_LADDER = {
    "TransitionClimbingLadderUpWaitingCrouched",
    "TransitionWaitingCrouchedClimbingLadderDown",
}
_ROBIN = (
    _WALL
    | _LADDER
    | {
        "WaitingCrouched",
        "TransitionWaitingCrouchedWalkingCrouched",
        "TransitionWalkingCrouchedWaitingCrouched",
        "WalkingCrouched",
        "ClimbingLadderUp",
        "ClimbingLadderDown",
        "DyingBow",
        "StandingUpBow",
        "Hitting",
        "HittingTarget",
        "TakingCrouched",
        "SearchingCrouched",
    }
)


def select(bank, actions):
    targets = {
        "RobinHood": _ROBIN,
        "MerryManB": _WALL | {a + "Crenel" for a in _WALL},
        "MerryManBow": _LADDER,
    }
    return (
        targets.get(bank, set()).intersection(actions),
        repair,
        ("WaitingUpright",) if bank in ("MerryManB", "MerryManBow") else (),
    )


# Handle, limb axis and outward normal through the ladder turn. The last
# descent frame switches to ladder coordinates and uses the climbing pose.
_TURN = [
    ([6, 30, 7], [0.52, -0.62, -0.58], [0, -1, 1]),
    ([5, 27, 7], [0.76, -0.49, -0.43], [0, -1, 1]),
    ([4, 23, 7], [0.91, -0.36, -0.2], [0, -1, 1]),
    ([3, 18, 8], [0.97, -0.25, 0.04], [0, -1, 1]),
    ([5, 11, 15], [0.83, 0.51, 0.22], [0.2, -1, 1]),
    ([11, 11, 10], [-0.12, 0.4, 0.91], [1, -1, 0]),
    ([13, -1, 1], [-0.35, 0.13, 0.93], [1, 0, 0]),
    ([9, -1, 0], [-0.94, 0.09, 0.34], [1, 0, 1]),
    ([5, 1, -5], [-1, -0.09, 0.05], [0, 0, 1]),
]


def _pitchfork(action, k, line, world, tracks, zoom):
    if line is None:
        return
    center, axis, _, _ = line
    # The tines travel under the parapet as he turns to descend.
    if action.endswith("DownCrenel") and k < 11:
        orientation = [0, -1, 0] if 1 <= k <= 4 else [-1, 0, 0]
    elif action.endswith("CrouchedCrenel") and k == 10:
        orientation = [-1, 0, 0]
    else:
        orientation = [1, 0, 0]
    if axis @ orientation < 0:
        axis = -axis
    wrist = world["RightHand"][:3, 3] * zoom
    offset = np.clip((wrist - center) @ axis, -14, 14)
    grip = _reach("Right", (center + offset * axis) / zoom, world, tracks, k)
    _pose(tracks, "Pole", k, grip - (offset + 6) * axis / zoom, axis)


def _seed(tracks, k, rest, weight, pitch=None):
    # The ladder starts upright despite the crouched name. For the vault,
    # turn the body face-down across the ledge before fitting the limbs.
    for key in tracks.keys() & rest.keys():
        name, kind = key
        if name in ("Pole", "Bow", "Upper string", "Lower string"):
            continue
        row = tracks[key][k]
        target = rest[key][0]
        if kind == "rotation":
            if target @ row < 0:
                target = -target
            row[:] = row * (1 - weight) + weight * target
            row[:] /= np.linalg.norm(row)
        elif pitch is None:
            row[:] = row * (1 - weight) + weight * target
    if pitch is not None:
        hips = tracks["Hips", "rotation"][k]
        rotation = Rotation.from_euler("YX", [180, pitch], degrees=True)
        hips[:] = (rotation * Rotation.from_quat(hips)).as_quat()


def repair(bank, clip, actor, tracks, original):
    zoom = _prepare(actor, bank)[2]
    data = setup(actor)
    n = len(clip.extras["frames"])
    key = clip.extras["actionId"]
    frames = embedded_frames(ASSETS, bank, key)
    previous = None
    if bank != "RobinHood":
        rest = tracks_for(
            actor, next(c for c in actor.a.animations if c.name == "WaitingUpright")
        )
    missing = bank == "RobinHood" and ("Staff", "translation") not in tracks
    if missing:
        tracks["Staff", "rotation"] = np.array([[0, 0, 0, 1]] * (n + 1), dtype="f")
        tracks["Staff", "translation"] = np.zeros((n + 1, 3), dtype="f")
        tracks["Staff", "scale"] = np.zeros((n + 1, 3), dtype="f")
    for k in range(n):
        rows = [d[k] for d in frames]
        if bank == "RobinHood":
            body, line = _cloud(bank, key, k)
            if line is None:
                candidate = fit(rows, False)
                if candidate is not None and 60 < candidate[2] < 80:
                    line = candidate[:2]
        else:
            pts, w = cloud(rows)
            body = pts[w < 0.31]
        if len(body) < 100:
            continue
        if bank == "MerryManBow":
            step = k if clip.name.endswith("Down") else n - 1 - k
            if step < 4:
                _seed(tracks, k, rest, (1, 0.86, 0.61, 0.32)[step])
                body, _ = _cloud(bank, key, k)
        if clip.name.endswith("DownCrenel") and 4 <= k <= 6:
            _seed(tracks, k, rest, 1, (86, 69, 38)[k - 4])
        before = actor.transforms({key: v[k] for key, v in tracks.items()})
        _register(actor, tracks, k, body, data, zoom, bank != "RobinHood")
        after = actor.transforms({key: v[k] for key, v in tracks.items()})
        world = {node.name: after[i] for i, node in enumerate(actor.nodes)}

        def shift(bone, props, k=k, before=before, after=after):
            j = actor.names[bone]
            for p in props:
                if (p, "translation") in tracks:
                    tracks[p, "translation"][k] += after[j, :3, 3] - before[j, :3, 3]

        if bank == "MerryManB":
            _pitchfork(clip.name, k, fit(rows, False), world, tracks, zoom)
            continue
        if bank == "MerryManBow":
            shift("Spine02", ("Quiver",))
            step = k if clip.name.endswith("Down") else n - 1 - k
            if step < len(_TURN):
                point, axis, normal = _TURN[step]
                grip = _reach("Left", np.array(point) / zoom, world, tracks, k)
                _bow(tracks, k, 1.71, grip, basis(axis, normal), None)
            continue
        if clip.name == "DyingBow":
            # The left hand drops to the waist, then reaches ahead as the
            # knees give way. Keep both undrawn strings rigid with the grip.
            point = [
                (2, 27, 13),
                (2, 26, 13),
                (3, 23, 14),
                (3, 21, 15),
                (3, 19, 15),
                (3, 13, 16),
                (4, 6, 18),
                (4, 3, 18),
            ][k]
            grip = _reach("Left", np.array(point) / zoom, world, tracks, k)
            delta = grip - tracks["Bow", "translation"][k]
            for p in ("Bow", "Top string", "Bottom string"):
                tracks[p, "translation"][k] += delta
        else:
            shift("LeftHand", ("Bow", "Top string", "Bottom string", "Arrow"))
        if line is None:
            shift("Spine02", ("Staff",))
            continue
        center, axis = line
        ref = (
            previous
            if previous is not None
            else Rotation.from_quat(tracks["Staff", "rotation"][k]).as_matrix()[:, 1]
        )
        if axis @ ref < 0:
            axis = -axis
        previous = axis
        center = center / zoom
        if clip.name == "HittingTarget":
            offset = np.clip((world["RightHand"][:3, 3] - center) @ axis, -0.45, 0.45)
            grip = _reach("Right", center + axis * offset, world, tracks, k)
            center = grip - axis * offset
        tracks["Staff", "scale"][k] = 1
        _pose(tracks, "Staff", k, center, axis)
