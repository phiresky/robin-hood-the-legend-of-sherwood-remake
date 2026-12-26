"""Reconstruct carried poles from the visible tips in the original views."""

from functools import lru_cache

import numpy as np
from scipy.spatial.transform import Rotation

from batches import height
from refine_soldiers import VIEWS, distances, fit
from refine_staff import apply_pose
from repair_staff import images, rig, shaft


@lru_cache(maxsize=6)
def lift(actor, bank, carrier):
    """Solve once for the lift, its held endpoint and its reversed drop."""
    name = "BeingLifted" + carrier
    clip = next(c for c in actor.a.animations if c.name == name)
    n = len(clip.extras["frames"])
    values = {
        (actor.nodes[c.target.node].name, c.target.path): actor.get(
            clip.samplers[c.sampler].output
        ).copy()
        for c in clip.channels
    }
    # Use the already fitted static pose when the last lift and held pose
    # are identical source frames but the hold has a closer body placement.
    if bank == "LittleJohn" or (bank == "MerryManStaff" and carrier == "LittleJohn"):
        held = next(c for c in actor.a.animations if c.name == "BeingCarried" + carrier)
        for channel in held.channels:
            key = actor.nodes[channel.target.node].name, channel.target.path
            if key in values:
                values[key][n - 1] = actor.get(held.samplers[channel.sampler].output)[0]
    node = "Pole" if bank == "MerryManStaff" else "Staff"
    zoom = height(bank) / rig(actor)[1]
    mesh = actor.a.meshes[actor.nodes[actor.names[node]].mesh]
    points = np.vstack([actor.get(p.attributes.POSITION) for p in mesh.primitives])
    length = np.ptp(points[:, 1]) * zoom
    observed = [shaft(images(bank, name, k), length) for k in range(n)]
    if any(entry is None for entry in observed):
        raise ValueError(f"{bank}/{name}: unresolved shaft")
    # Keep one physical length for the entire lift, even in views where
    # a tip overlaps the carrier. Choose the closest equivalent pole axis.
    size = np.median([entry[2] for entry in observed])
    prev = Rotation.from_quat(values[node, "rotation"][0])
    for k, (center, axis, _) in enumerate(observed):
        source = prev.apply([0.0, 1.0, 0.0])
        if axis @ source < 0:
            axis = -axis
        prev = Rotation.align_vectors(axis, source)[0] * prev
        values[node, "rotation"][k] = prev.as_quat()
        values[node, "translation"][k] = center / zoom
        values[node, "scale"][k] = [1, size / length, 1]
        fields = distances(bank, clip.extras["actionId"], k)
        if len(fields) == len(VIEWS):
            correction = fit(actor, values, k, fields, zoom, np.zeros(3), True)
            apply_pose(actor, values, k, correction, zoom)
    return values


def repair(bank, action, actor, tracks):
    if bank not in ("RobinHood", "LittleJohn", "MerryManStaff"):
        return
    if not action.startswith(("BeingLifted", "BeingDropped", "BeingCarried")):
        return
    carrier = "LittleJohn" if action.endswith("LittleJohn") else "PeasantC"
    source = lift(actor, bank, carrier)
    # The source cuts a carrier-shaped hole into some lifts. Keeping the
    # full body and letting the depth buffer occlude it also works in 3D.
    for key, values in source.items():
        rows = values[:-1]
        if action.startswith("BeingCarried"):
            rows = rows[-1:]
        elif action.startswith("BeingDropped"):
            rows = rows[::-1]
        tracks[key] = np.concatenate((rows, rows[-1:]))
