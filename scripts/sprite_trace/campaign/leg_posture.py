"""Recover anatomical knee axes and limit ankle twist on fitted biped motions.

The body mesh, bind skeleton and root motion stay fixed. Angles are measured
relative to the character's own bind pose. Distances use native sprite pixels.
"""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from batches import height, reference_height
from carryfit import subset
from cast_export import export
from repair_cast import append_track, save, validate
from scipy.spatial.transform import Rotation
from stock_playback import world_matrices


def unit(v):
    return v / np.linalg.norm(v, axis=-1, keepdims=True).clip(min=1e-10)


def orientation(m):
    return m[..., :3, :3] / np.linalg.norm(m[..., :3, :3], axis=-2)[..., None, :]


def dot(x, y):
    return (x * y).sum(-1)


def apply_matrix(q, w):
    return np.einsum("...ij,...j->...i", q, w)


def transpose(q):
    return q.swapaxes(-1, -2)


def degrees(R):
    return np.rad2deg(
        np.arccos(((np.trace(R, axis1=-1, axis2=-2) - 1) / 2).clip(-1, 1))
    )


def basis(x, y):
    z = unit(np.cross(x, y))
    return np.stack((np.cross(y, z), y, z), axis=-1)


def ease(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def roll(prior, src, axis):
    A = apply_matrix(src, np.broadcast_to([1.0, 0.0, 0.0], axis.shape))
    B = apply_matrix(prior, np.broadcast_to([1.0, 0.0, 0.0], axis.shape))
    return dot(axis, np.cross(A, B))


def around(src, axis, theta):
    return Rotation.from_rotvec(axis * theta[:, None]).as_matrix() @ src


def knee_plane(a, w, side, px, b):
    """Swivel the knee about the hip-to-ankle line, keeping both link lengths."""
    P, H, K, A, Tp = [
        a.names[n]
        for n in ("Hips", side + "UpLeg", side + "Leg", side + "Foot", side + "ToeBase")
    ]
    hip, knee, foot = w[:, [H, K, A]][:, :, :3, 3].transpose(1, 0, 2) * px
    h, k, f = b[[H, K, A], :3, 3] * px
    thigh_up = unit(h - k)
    shin_up = unit(k - f)
    x = unit(np.cross(thigh_up, shin_up))
    x *= np.sign(x[0])
    if x[0] < 0.85:
        x = np.array([1.0, 0.0, 0.0])
    thigh_basis = basis(x, thigh_up)
    shin_basis = basis(x, shin_up)
    up = unit(hip - foot)
    first = knee - hip
    center = hip + up * dot(up, first)[:, None]
    r = knee - center
    radius = np.linalg.norm(r, axis=1)
    ref = unit(np.cross(up, r))
    pelvis, old_thigh, old_shin, old_foot = (
        orientation(w[:, n]) @ orientation(b[n]).T for n in (P, H, K, A)
    )
    # project desired flexion axis onto the knee's swivel plane
    foot_axis = old_foot @ shin_basis[:, 0]
    hip_axis = pelvis @ thigh_basis[:, 0]

    # Distinguish normal sagittal flexion from twist.
    def side_angle(b0, b1):
        return np.degrees(np.arccos(np.clip(dot(b0, b1), -1, 1)))

    thigh_axis = old_thigh @ thigh_basis[:, 0]
    shin_axis = old_shin @ shin_basis[:, 0]
    err = np.maximum.reduce(
        [
            side_angle(shin_axis, foot_axis),
            side_angle(thigh_axis, hip_axis) * 0.83,
            side_angle(thigh_axis, shin_axis),
        ]
    )
    bad = ease((err - 45.0) / 55.0)
    # Keep reliable bend planes and downweight visibly rolled feet.
    good = 1.0 - ease((side_angle(foot_axis, hip_axis) - 45.0) / 45.0)
    bend_weight = radius**1.65 * 1.4
    target = (
        foot_axis * (1.9 * good[:, None] + 0.32)
        + hip_axis * 2.35
        + (thigh_axis + shin_axis) * (0.92 - 0.65 * bad[:, None])
        + ref * bend_weight[:, None]
    )
    front = unit(np.cross(target, up))
    axis = np.cross(up, front)
    result = center + radius[:, None] * front
    new_thigh_axis = unit(hip - result)
    new_shin_axis = unit(result - foot)
    thigh = basis(axis, new_thigh_axis) @ thigh_basis.T
    shin = basis(axis, new_shin_axis) @ shin_basis.T
    if np.any(np.linalg.norm(front, axis=-1) < 0.999):
        raise ValueError(f"{side}: degenerate leg bend plane")
    upper_twist = 0.29 * roll(old_thigh, thigh, new_thigh_axis) * (
        1 - bad
    ) + 0.41 * roll(pelvis, thigh, new_thigh_axis)
    lower_twist = 0.32 * roll(old_shin, shin, new_shin_axis) * (1 - bad) + 0.42 * roll(
        old_foot, shin, new_shin_axis
    ) * (0.5 + 0.5 * good)
    thigh = around(thigh, new_thigh_axis, 0.73 * upper_twist + 0.27 * lower_twist)
    shin = around(shin, new_shin_axis, 0.84 * lower_twist + 0.16 * upper_twist)
    # Recover the mild off-axis swing in poses that already have a plausible
    # knee hinge. Twist the straight leg bones around their long axes only.
    thigh_error = degrees(transpose(thigh) @ old_thigh)
    shin_error = degrees(transpose(shin) @ old_shin)
    ankle_angle = degrees(transpose(old_shin) @ old_foot)
    severity = np.maximum.reduce(
        [
            ease((thigh_error - 6.0) / 34.0),
            ease((shin_error - 6.0) / 34.0),
            ease((ankle_angle - 33.0) / 24.0),
        ]
    )
    corrected = []
    for raw, aim, old_vec, new_vec in [
        (old_thigh, thigh, unit(hip - knee), new_thigh_axis),
        (old_shin, shin, unit(knee - foot), new_shin_axis),
    ]:
        aligned = swing(old_vec, new_vec, raw)
        rv = Rotation.from_matrix(transpose(aim) @ aligned).as_rotvec()
        corrected.append(
            aim @ Rotation.from_rotvec(rv * (1.0 - severity[:, None])).as_matrix()
        )
    thigh, shin = corrected
    return (
        [pelvis, old_thigh, old_shin, old_foot, thigh, shin],
        (hip, knee, foot, result),
        [P, H, K, A, Tp],
    )


def soft_limit(shin, F, max_angle=50.0, span=10.0):
    v = Rotation.from_matrix(transpose(shin) @ F).as_rotvec()
    angle = np.linalg.norm(v, axis=1)
    lo = np.radians(max_angle)
    band = np.radians(span)
    mag = np.minimum(angle, lo) + band * np.tanh(np.maximum(0.0, angle - lo) / band)
    # Turn away from the shortest-path singularity for a reversed foot.
    mag *= 1.0 - ease((angle - np.deg2rad(116)) / np.deg2rad(64))
    return (
        shin
        @ Rotation.from_rotvec(v * (mag / angle.clip(min=1e-10))[:, None]).as_matrix()
    )


def swing(direction, target, old):
    return (
        Rotation.from_quat(
            np.column_stack([np.cross(direction, target), 1 + dot(direction, target)])
        ).as_matrix()
        @ old
    )


def relocate(hip, pole, foot, thigh, shin, desired):
    """Solve the two-link chain with its original bend direction and a new ankle target."""
    up = unit(hip - desired)
    h2 = dot(hip - pole, hip - pole)
    r2 = dot(pole - foot, pole - foot)
    d = np.linalg.norm(hip - desired, axis=1)
    high = np.sqrt(h2) + np.sqrt(r2)
    low = abs(np.sqrt(h2) - np.sqrt(r2))
    length = np.clip(d, low + 0.00001, high)
    along = (h2 - r2 + length**2) / (2 * length)
    radius = np.sqrt(np.maximum(h2 - along**2, 0))
    before = unit(hip - foot)
    lower = hip - up * length[:, None]
    reject = pole - hip - dot(pole - hip, before)[:, None] * before
    sagittal = np.cross(thigh[:, :, 0], before)
    front = unit(
        np.where(
            np.linalg.norm(reject, axis=-1, keepdims=True) < 1.0e-6, sagittal, reject
        )
    )
    if (
        np.any(dot(before, up) < -0.99999)
        or np.any(d < 1e-6)
        or np.any(np.linalg.norm(front, axis=-1) < 0.999)
    ):
        raise ValueError("Cannot determine a knee plane for folded or reversed feet")
    # Parallel transport the bend direction into the new hip-to-ankle plane.
    front = front - dot(front, up)[:, None] / (1.0 + dot(before, up))[:, None] * (
        before + up
    )
    center = hip - up * along[:, None] + front * radius[:, None]
    return (
        swing(unit(hip - pole), unit(hip - center), thigh),
        swing(unit(pole - foot), unit(center - lower), shin),
        center,
        lower,
    )


def constrain(hip, knee, foot, thigh, shin, old_foot, anchor, offset):
    """Iterate heel position and rotation together to keep planted toes in place."""
    shoe = soft_limit(shin, old_foot)
    flagged = np.flatnonzero(degrees(transpose(shin) @ old_foot) > 50.0)
    if not len(flagged):
        return thigh, shin, shoe, knee
    # Blend away the toe constraint over three sprite pixels of lift.
    weight = 1.0 - ease((anchor[flagged, 1] - 1.7) / 3.0)
    previous = old_foot[flagged]
    current = shoe[flagged]
    inputs = tuple(v[flagged] for v in (hip, knee, foot, thigh, shin))
    for _ in range(16):
        desired = (
            foot[flagged] + apply_matrix(previous - current, offset) * weight[:, None]
        )
        upper, lower, pole, _ = relocate(*inputs, desired)
        goal = soft_limit(lower, previous)
        delta = Rotation.from_matrix(transpose(current) @ goal).as_rotvec()
        current = current @ Rotation.from_rotvec(delta * 0.67).as_matrix()
        if np.max(np.linalg.norm(delta, axis=1)) < 1.0e-8:
            break
    thigh[flagged] = upper
    shin[flagged] = lower
    shoe[flagged] = goal
    knee[flagged] = pole
    return thigh, shin, shoe, knee


def correct_side(a, w, side, px, b, tr):
    (
        (pelvis, old_thigh, old_shin, old_foot, thigh, shin),
        (hip, knee, foot, result),
        (P, H, K, A, Tp),
    ) = knee_plane(a, w, side, px, b)
    thigh, shin, shoe, result = constrain(
        hip,
        result,
        foot,
        thigh,
        shin,
        old_foot,
        w[:, Tp, :3, 3] * px,
        (b[Tp, :3, 3] - b[A, :3, 3]) * px,
    )
    world_rotations = [
        orientation(w[:, P]),
        thigh @ orientation(b[H]),
        shin @ orientation(b[K]),
        shoe @ orientation(b[A]),
    ]
    for n, y, z in zip((H, K, A), world_rotations, world_rotations[1:]):
        tr[a.nodes[n].name, "rotation"] = Rotation.from_matrix(
            transpose(y) @ z
        ).as_quat()
    return np.column_stack(
        [
            np.linalg.norm(knee - result, axis=1),
            degrees(transpose(old_shin) @ old_foot),
            degrees(transpose(shin) @ shoe),
            degrees(transpose(pelvis) @ old_thigh),
            degrees(transpose(pelvis) @ thigh),
            np.linalg.norm(foot - hip, axis=1),
        ]
    )


SIDES = ("Left", "Right")


def leg_tracks(actor, clip):
    return {
        (actor.nodes[c["target"]["node"]].name, c["target"]["path"]): actor.get(
            clip["samplers"][c["sampler"]]["output"]
        )
        for c in clip["channels"]
    }


def solve(actor, tracks, px, bind=None):
    """Update rotations only. All other joints and all key times stay intact."""
    if bind is None:
        bind = actor.transforms()
    if not all(
        (side + part, "rotation") in tracks
        for side in SIDES
        for part in ("UpLeg", "Leg", "Foot")
    ):
        raise ValueError("This solver requires the animated biped leg chains")
    w = world_matrices(actor, tracks)
    stats = []
    for side in SIDES:
        stats.append(correct_side(actor, w, side, px, bind, tracks))
    refined = world_matrices(actor, tracks)
    errors = []
    for side in SIDES:
        toe = actor.names[side + "ToeBase"]
        low = w[:, toe, 1, 3] * px
        moved = np.linalg.norm(refined[:, toe, :3, 3] - w[:, toe, :3, 3], axis=1) * px
        errors.append(np.max(np.where((low < 1.4) & (low > -2.0), moved, 0.0)))
    return np.max(np.array(stats), axis=(0, 1)), max(errors)


def build(src, dst, only=None):
    """Apply the adjustment to both native and inserted playback keys."""
    if src.resolve() == dst.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the motion source intact")
    actor, doc = subset(src, ())
    bind = actor.transforms()
    if src.stem.startswith("Knight"):
        raise ValueError("Mounted riders need saddle and stirrup constraints")
    if only is not None and set(only) - {c["name"] for c in doc["animations"]}:
        raise ValueError("Requested action missing from bank")
    bank = src.stem
    if "KHR_materials_variants" in doc.get("extensions", {}):
        bank = doc["extensions"]["KHR_materials_variants"]["variants"][0]["name"]
    px = height(bank) / reference_height(actor.a.asset.extras, np.ptp(actor.v[:, 1]))
    report = {}
    binary = bytearray(actor.data)
    for clip in doc["animations"]:
        name = clip["name"]
        if only is not None and name not in only:
            continue
        tracks = leg_tracks(actor, clip)
        maxima, toe = solve(actor, tracks, px, bind)
        report[name] = {
            "max_knee_move": float(maxima[0]),
            "ankle_before": float(maxima[1]),
            "ankle_after": float(maxima[2]),
            "ground_toe_move": float(toe),
        }
        for side in SIDES:
            for part in ("UpLeg", "Leg", "Foot"):
                node = side + part
                values = tracks[node, "rotation"]
                out = validate(
                    values, "rotation", len(values) - 1, clip["extras"]["loop"]
                )
                append_track(doc, binary, clip, (actor.names[node], "rotation"), out)
    dst.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        staged = Path(tmp) / dst.name
        save(staged, doc, binary)
        export(staged, dst)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    parser.add_argument("--only", action="append")
    print(json.dumps(build(**vars(parser.parse_args())), indent=2))
