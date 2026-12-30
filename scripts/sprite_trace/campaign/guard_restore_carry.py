"""Set a patrolling guard's halberd on the pauldron.

Apply to the smooth Guard A bank after guard_restore_pole and before native
sampling. Keep the traced shaft angle, finger poses and gait. Rotate the
clavicle under the load, then solve the arm to retain the grip.
"""

import argparse
from pathlib import Path

import numpy as np
from carryfit import subset
from guard_restore_ik import apply, arm, exp, norm, turn, unit
from guard_restore_playback import read_tracks, refine, write_tracks
from guard_restore_pole import POSITION, ramp
from guard_restore_pole_mesh import profile
from guard_restore_prone_ik import correct, elbow
from guard_restore_release import fractions
from halberd import prop_scale
from repair_cast import save, validate
from scipy.sparse import coo_matrix
from stock_playback import world_matrices

PATROL = {
    "WalkingUpright",
    "WalkingStairs",
    "Turning",
    "TransitionWaitingUprightWalkingUpright",
    "TransitionWalkingUprightRunningUpright",
}

# A right-handed carry. The pauldron rolls back as the halberd comes to
# rest. The wood can rise a little above its traced line near heel strike.
ROLL = np.deg2rad([-12, -14, 16])
LIFT = np.array([-0.76, 0.65, 0.09])


def loaded_arm(anchors, bases, weight, shift):
    """Keep the original wrist orientation and the lengths of all three links."""
    shoulder, start, joint, wrist = np.moveaxis(anchors, 1, 0)
    upper = joint - start
    lower = wrist - joint
    roll = exp(weight[:, None] * ROLL)
    new_start = shoulder + apply(roll, start - shoulder)
    reach = wrist + shift
    guide = joint + 0.55 * (new_start - start) + 0.45 * shift
    bend = elbow(new_start, reach, norm(upper), norm(lower), guide)
    pose = bases.copy()
    pose[:, 0] = roll @ bases[:, 0]
    pose[:, 1] = exp(turn(unit(upper), unit(bend - new_start))) @ bases[:, 1]
    pose[:, 2] = exp(turn(unit(lower), unit(reach - bend))) @ bases[:, 2]
    return pose


def support(offsets, axis, normal, radius):
    """How far to move the shaft along normal so its side meets the armour."""
    along = offsets @ normal
    across = offsets @ np.cross(axis, normal)
    q = radius**2 - across**2
    active = (q >= 0) & (radius > 0)
    if not active.any():
        return 0.0  # No point on the pauldron lies in the shaft's path.
    return np.max(along[active] + np.sqrt(q[active]))


class Pauldron:
    def __init__(self, actor, px):
        names = np.array([actor.nodes[n].name for n in actor.ids])
        dominant = actor.j[np.arange(len(actor.j)), actor.w.argmax(1)]
        keep = np.isin(names[dominant], ["RightArm", "RightShoulder"])
        joints = actor.j[keep]
        if not len(joints):
            raise ValueError("Missing armour surface")
        rows = np.broadcast_to(
            np.arange(len(joints))[:, None, None], (*joints.shape, 4)
        )
        cols = joints[:, :, None] * 4 + np.arange(4)
        values = px * actor.coords[keep, None] * actor.w[keep, :, None]
        self.matrix = coo_matrix(
            (values.ravel(), (rows.ravel(), cols.ravel())),
            shape=(len(joints), len(actor.ids) * 4),
        ).tocsr()
        self.matrix.eliminate_zeros()
        self.profile = np.asarray([(y, r) for y, r, _ in profile("Guard A")]).T

    def clearance(self, actor, world, centers, axes, normals, scales):
        skin = (world[:, actor.ids] @ actor.inv)[:, :, :3]
        v = self.matrix @ skin.transpose(1, 3, 0, 2).reshape(len(actor.ids) * 4, -1)
        result = []
        for points, center, axis, normal, size in zip(
            v.reshape(len(v), -1, 3).transpose(1, 0, 2), centers, axes, normals, scales
        ):
            offsets = points - center
            height = offsets @ axis / size
            radii = np.interp(height, *self.profile, left=0, right=0) * size
            result.append(support(offsets, axis, normal, radii + (radii > 0) * 0.13))
        return np.array(result)


def envelope(times, values, loop):
    """Filter over elapsed time. The last sample duplicates a pose."""
    elapsed = times[:-1] - times[0]
    duration = times[-1] - times[0]
    distance = np.abs(elapsed[:, None] - elapsed)
    if loop:
        distance = np.minimum(distance, duration - distance)
    # Adaptive playback keys cluster at the fastest parts of each gesture.
    # Weight a sample by its time interval so these clusters don't dominate.
    width = min(0.038, duration / 8)
    weights = np.exp(-0.5 * (distance / width) ** 2) * np.diff(times)
    result = (weights @ values[:-1]) / weights.sum(1)
    return np.r_[result, result[0 if loop else -1]]


def carry(actor, px, armour, source, times, loop):
    if (
        np.min(fractions(source, "Guard A", "Right")) < 0.999
        or np.max(fractions(source, "Guard A", "Left")) > 0.001
    ):
        raise ValueError("Expected the halberd in the right hand only")
    world = world_matrices(actor, source)
    pole = world[:, actor.names["Pole"]]
    centers = pole[:, :3, 3] * px
    axes = unit(pole[:, :3, 1])
    scales = norm(pole[:, :3, 1])[:, 0]
    normals = unit(LIFT - axes * (axes @ LIFT)[:, None])
    nodes, anchors, bases, _ = arm(actor, "Right", world, px)
    keys = np.arange(len(world))

    def pose(weight, shift):
        moved = loaded_arm(anchors, bases, weight, shift)
        tracks = dict(source)
        for node in nodes:
            key = actor.nodes[node].name, "rotation"
            tracks[key] = source[key].copy()
        correct(actor, tracks, keys, nodes, bases, moved, shoulder=True)
        return tracks

    def depth(w):
        return armour.clearance(actor, w, centers, axes, normals, scales)

    # Estimate the smallest roll that supports the wood. Re-evaluate the
    # skinned surface because the pauldron and sleeve don't move as one.
    zero = np.zeros_like(centers)
    load = ramp((-axes[:, 2] - 0.31) / 0.26)
    high = pose(load, zero)
    before = depth(world)
    after = depth(world_matrices(actor, high))
    amount = np.clip(before / (before - after).clip(min=0.02), 0, 1)
    weight = load * envelope(times, amount, loop)
    contact = pose(weight, zero)
    needed = depth(world_matrices(actor, contact)).clip(min=0)
    shift = normals * np.maximum(needed, envelope(times, needed, loop))[:, None]
    if norm(shift).max() > 0.85:
        raise ValueError("Unexpected halberd offset under load")
    tracks = pose(weight, shift)
    tracks[POSITION] = (source[POSITION] + shift / px).astype("<f4")
    for key, values in tracks.items():
        if values is not source[key]:
            tracks[key] = validate(values, key[1], len(times) - 1, loop)
    return tracks


def build(path, output):
    if path.resolve() == output.resolve():
        raise ValueError("Use a separate output file")
    actor, doc = subset(path, ())
    if (
        path.stem.removesuffix("00") != "Guard A"
        or "RightCurlThumb1" not in actor.names
    ):
        raise ValueError("Expected the restored Guard A bank")
    if any(actor.names["Pole"] in n.get("children", []) for n in doc["nodes"]):
        raise ValueError("Pole tracks must be in world coordinates")
    px = prop_scale(actor, "Guard A00")
    armour = Pauldron(actor, px)
    data = bytearray(actor.data)
    total = 0
    for clip in doc["animations"]:
        if clip["name"] not in PATROL:
            continue
        times, original, interpolation = read_tracks(actor, clip)
        try:
            tracks = carry(actor, px, armour, original, times, clip["extras"]["loop"])
            refined, tracks = refine(actor, "Guard A", px, tracks, interpolation, times)
        except ValueError as exc:
            raise ValueError(f"{clip['name']}: {exc}") from exc
        total += write_tracks(actor, doc, data, clip, times, original, refined, tracks)
    save(output, doc, data)
    return total


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(args.path.name, build(args.path, args.output), "additional playback keys")
