"""Refit the parapet vault and execution follow-through in all sprite views."""

import numpy as np
from scipy.spatial.transform import Rotation

from refine_heroes import _solve
from repair_civilians import JOINTS, _prepare, _reference
from repair_heroes import _orient, _reach, _unit


def _pose(tracks, k):
    return {key: v[k].copy() for key, v in tracks.items()}


def _plant(actor, tracks, k, zoom):
    # The axe winds up without moving the feet. Transfer the grip to
    # the planted stance without introducing an axial twist at the waist.
    target = tracks["Hatchet", "translation"][k] * zoom
    for (name, path), v in tracks.items():
        if path == "rotation" and (
            name in ("Hips", "Spine02", "Spine01", "Spine")
            or name.endswith(("Leg", "Foot", "ToeBase"))
        ):
            v[k] = v[0]
    world = actor.transforms(_pose(tracks, k))
    grip = _reach(actor, tracks, k, "Right", target, zoom, world, "Stuteley")
    tracks["Hatchet", "translation"][k] = grip / zoom


def _strike(actor, tracks, k, zoom):
    # Both contact frames hold the same pose. The flail and chain cross
    # the body horizontally, with the shield lying flat along the back.
    world = actor.transforms(_pose(tracks, k))
    grip = _reach(
        actor,
        tracks,
        k,
        "Right",
        np.array([-2.0, 23.0, 21.0]),
        zoom,
        world,
        "WillScarlet",
    )
    _reach(
        actor,
        tracks,
        k,
        "Left",
        np.array([4.0, 24.0, 18.0]),
        zoom,
        world,
        "WillScarlet",
    )
    axis = _unit(np.array([0.12, 0.08, 1.0]))
    tracks["Flail", "translation"][k] = grip / zoom
    tracks["Chain", "translation"][k] = grip / zoom + axis * 0.226 * 1.79
    _orient(tracks, k, "Flail", axis)
    _orient(tracks, k, "Chain", np.array([0.1, -0.12, 1.0]))


def repair(bank, action, actor, tracks):
    climb = bank == "RobinTown" and action.endswith("Crenel")
    if not climb and (
        action != "ExecutingSword"
        or bank not in ("WillScarlet", "LadyMarian", "Stuteley", "RobinTown")
    ):
        return
    clip = next(c for c in actor.a.animations if c.name == action)
    count = len(clip.extras["frames"])
    _, parents, zoom, *_ = _prepare(actor, bank)
    basis = actor.transforms()[parents[0], :3, :3]
    limits = np.r_[
        [18, 94, 18] if climb else [10, 12, 12],
        np.repeat([0.65, 0.42, 0.33, 0.32, 0.72, 0.74, 0.72, 0.74, 0.70, 0.70], 3),
    ]
    for k in range(count):
        # Keep the existing keys where the transition already aligns better
        # than the unconstrained fit, especially at the change of origin.
        if climb and k in ((0, 9) if "WallUp" in action else (2, 9, 10, 11)):
            continue
        if bank == "RobinTown" and not climb and k == 5:
            continue
        if not climb and (
            k == 0 or k == count - 1 or (bank == "WillScarlet" and k < 7)
        ):
            continue
        if bank == "LadyMarian" and k == 8:
            for v in tracks.values():
                v[k] = v[9]
        if bank == "Stuteley" and k in (1, 2, 3, 4):
            _plant(actor, tracks, k, zoom)
        if bank == "WillScarlet" and k in (9, 10):
            if k == 10:
                for v in tracks.values():
                    v[k] = v[9]
                continue
            _strike(actor, tracks, k, zoom)
        pose = _pose(tracks, k)
        ref = _reference(bank, clip.extras["actionId"], k)
        if ref is None:
            continue
        delta, props = _solve(actor, bank, pose, ref, limits)
        tracks["Hips", "translation"][k] += np.linalg.solve(basis, delta[:3] / zoom)
        for name, rv in zip(JOINTS, delta[3:].reshape(-1, 3), strict=True):
            q = tracks[name, "rotation"]
            q[k] = (Rotation.from_rotvec(rv) * Rotation.from_quat(q[k])).as_quat()
        old = actor.transforms(pose)
        new = actor.transforms(_pose(tracks, k))
        attached = {name: joint for name, joint, _ in props}
        if bank == "RobinTown":
            for (name, path), v in tracks.items():
                if path == "scale" and v[k].any() and (name != "Sword" or climb):
                    attached[name] = actor.names[
                        "Hips" if name in ("Sword", "Scabbard") else "Spine"
                    ]
        for name, joint in attached.items():
            pos = tracks[name, "translation"][k]
            if joint in (actor.names["Spine"], actor.names["Hips"]):
                rot = Rotation.from_matrix(
                    new[joint, :3, :3] @ np.linalg.inv(old[joint, :3, :3])
                )
                pos[:] = new[joint, :3, 3] + rot.apply(pos - old[joint, :3, 3])
                q = tracks[name, "rotation"][k]
                q[:] = (rot * Rotation.from_quat(q)).as_quat()
            else:
                pos += new[joint, :3, 3] - old[joint, :3, 3]
