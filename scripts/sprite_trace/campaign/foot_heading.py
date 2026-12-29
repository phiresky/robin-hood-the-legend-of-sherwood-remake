"""Set boot heading from the sole, keeping the leg lengths and playback keys."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from carryfit import subset
from cast_export import export
from leg_posture import (
    SIDES,
    degrees,
    ease,
    leg_tracks,
    orientation,
    relocate,
    soft_limit,
    transpose,
)
from repair_cast import append_track, save, validate
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation
from stock_playback import world_matrices


def sole(a, bind, side):
    """Estimate the long axis in the horizontal plane of the unposed boot."""
    ankle, toe = [a.names[side + x] for x in ("Foot", "ToeBase")]
    h = np.ptp(a.v[:, 1])
    weight = (a.w * np.isin(np.asarray(a.ids)[a.j], [ankle, toe])).sum(1)
    v = a.v[weight > 0.55]
    if len(v) < 20:
        raise ValueError(f"{side}: no boot surface")
    bottom = v[v[:, 1] < v[:, 1].min() + 0.04 * h]
    values, axes = np.linalg.eigh(np.cov(bottom[:, [0, 2]].T))
    x, z = axes[:, -1]
    angle = np.arctan2(x * np.sign(z), abs(z))
    # A long skirt can outweigh the actual toe vertices on some rigs.
    if abs(angle) > 0.68 or values[1] < 1.5 * values[0]:
        angle = 0
    shoe = Rotation.from_euler("y", angle).as_matrix()
    points = v[ConvexHull(v).vertices] - bind[ankle, :3, 3]
    return shoe, points


def adjusted(foot, base, pelvis, side, stance, walking):
    # The toe vector slopes down in bind pose. Read heading from the
    # transverse axle, which stays horizontal even at toe-off.
    frame = foot @ base
    yaw = np.arctan2(-frame[:, 2, 0], frame[:, 0, 0])
    pitch = np.arctan2(-frame[:, 1, 2], frame[:, 1, 1])
    roll = np.arcsin(frame[:, 1, 0].clip(-1, 1))
    sign = 1 if side == "Left" else -1
    target = sign * np.radians(8 if walking else 12) + pelvis[:, 0, 2] * (
        0.09 if walking else 0.22
    )
    err = yaw - target
    # Keep steps asymmetric and preserve deliberate turns of the whole body.
    width = 0.11 if walking else 0.19
    heading = target + width * np.tanh(err / width)
    tilt = 0.22 * np.tanh(roll / 0.22) * (1 - 0.83 * stance)
    flex = np.clip(pitch, -0.47, 1.30) * (1 - 0.88 * stance)
    wanted = (
        Rotation.from_euler("YZX", np.column_stack([heading, tilt, flex])).as_matrix()
        @ base.T
    )
    valid = (1 - ease((abs(yaw) - 1.12) / 0.75)) * (1 - ease((abs(roll) - 0.55) / 0.49))
    valid *= 1 - ease((abs(pitch) - 1.83) / 0.58)
    valid *= ease((pelvis[:, 2, 2] + 0.15) / 0.60)
    change = Rotation.from_matrix(wanted @ transpose(foot)).as_rotvec()
    valid *= np.minimum(1, 0.70 / np.linalg.norm(change, axis=1).clip(min=1e-8))
    return change * valid[:, None]


def weights(times, loop):
    """Smooth in seconds, including uneven inserted samples near contacts."""
    dt = abs(times[:, None] - times)
    if loop:
        dt = np.minimum(dt, times[-1] - dt)
    weights = np.exp(-0.5 * (dt / 0.054) ** 2)
    if loop:
        weights[:, [0, -1]] *= 0.5
    return weights / weights.sum(1, keepdims=True)


def solve(a, bind, boots, tr, action, times, loop):
    blend = weights(times, loop)

    w = world_matrices(a, tr)
    height = np.ptp(a.v[:, 1])
    walking = any(x in action for x in ("Walking", "Running", "Strafing"))
    info = []
    for side in SIDES:
        ids = [
            a.names[x] for x in ("Hips", side + "UpLeg", side + "Leg", side + "Foot")
        ]
        _, h, k, p = ids
        pelvis, thigh, shin, foot = [
            orientation(w[:, i]) @ orientation(bind[i]).T for i in ids
        ]
        hip, knee, ankle = [w[:, i, :3, 3] for i in (h, k, p)]
        base, points = boots[side]
        low = (foot[:, 1] @ points.T).min(1) + ankle[:, 1]
        upright = ease((hip[:, 1] - ankle[:, 1] - 0.23 * height) / (0.16 * height))
        contact = 1 - ease((low / height - 0.004) / 0.037)
        stance = contact * upright * (1 - ease((ankle[:, 1] / height - 0.089) / 0.05))
        if walking:
            stance *= 1 - ease((abs((foot @ base)[:, 1, 2]) - 0.15) / 0.50)
        correction = adjusted(foot, base, pelvis, side, stance, walking)
        correction *= ease((hip[:, 1] / height - 0.16) / 0.18)[:, None]
        turn = blend @ correction
        # A long authored hold can end in a single large change. Limit the
        # added turn uniformly along the clip, including its closing sample.
        peak = np.linalg.norm(np.diff(turn, axis=0), axis=1).max(initial=0)
        turn *= min(1, np.radians(12) / max(peak, 1.0e-8))
        target = Rotation.from_rotvec(turn).as_matrix() @ foot
        shoe = target
        goal = ankle.copy()
        # Do not let contact correction abruptly flex a straight leg.
        support = ease((hip[:, 1] - ankle[:, 1] - 0.12 * height) / (0.21 * height))
        for _ in range(3):
            # Keep the sole on the floor, without pushing a lifted leg down.
            depth = (shoe[:, 1] @ points.T).min(1)
            correction = np.clip(
                -depth - ankle[:, 1] - 0.005 * height, -0.06 * height, 0.055 * height
            )
            raw = correction * support * contact
            level = blend @ raw
            # Keep key poses near their support plane while easing into swing.
            tight = level + np.clip(raw - level, -0.015 * height, 0.015 * height) * 0.22
            hold = np.clip(
                tight, correction - 0.009 * height, correction + 0.005 * height
            )
            goal[:, 1] = ankle[:, 1] + tight + (hold - tight) * support * contact
            upper, lower, pole, heel = relocate(hip, knee, ankle, thigh, shin, goal)
            shoe = soft_limit(lower, target, 54, 6)

        # Near full extension a millimetre of ankle movement can produce a
        # much larger knee movement. Ease only those clips where the IK adds
        # a fast knee snap. Re-solving keeps the original bone lengths.
        def step(v):
            return np.linalg.norm(np.diff(v, axis=0), axis=1)

        limit = height * np.clip(np.diff(times) * 0.5, 0.008, 0.031)
        for _ in range(3):
            excess = (step(pole) - step(knee)) / limit
            worst = excess.max(initial=0)
            if worst <= 1.02:
                break
            gain = max(0.25, 1.0 / worst)
            goal = ankle + (goal - ankle) * gain
            turn *= gain
            upper, lower, pole, heel = relocate(hip, knee, ankle, thigh, shin, goal)
            shoe = soft_limit(
                lower, Rotation.from_rotvec(turn).as_matrix() @ foot, 54, 6
            )
        for i, node, parent, result in zip(
            ids[:-1], ids[1:], (pelvis, upper, lower), (upper, lower, shoe), strict=True
        ):
            local = (
                transpose(parent @ orientation(bind[i]))
                @ result
                @ orientation(bind[node])
            )
            tr[a.nodes[node].name, "rotation"] = Rotation.from_matrix(local).as_quat()
        newlow = (shoe[:, 1] @ points.T).min(1) + heel[:, 1]
        info.append(
            np.stack(
                [
                    low,
                    newlow,
                    np.linalg.norm(pole - knee, axis=1),
                    degrees(transpose(lower) @ shoe),
                ],
                axis=1,
            )
        )
    return np.vstack(info)


def eligible(name):
    return not any(
        x in name
        for x in (
            "Climbing",
            "Sitting",
            "Falling",
            "Dying",
            "Dead",
            "Unconscious",
            "Carried",
            "Lifted",
            "Dropped",
            "Hidden",
            "Rolling",
            "Jump",
            "Hanging",
            "Sleeping",
            "Swimming",
            "Stairs",
            "Shoulders",
        )
    )


def build(src, dst, only=None):
    if src.resolve() == dst.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep source intact")
    if src.stem.startswith("Knight"):
        raise ValueError("Mounted riders require stirrup constraints")
    a, doc = subset(src, ())
    if only is not None and set(only) - {c["name"] for c in doc["animations"]}:
        raise ValueError("Requested action missing from bank")
    bind = a.transforms()
    boots = {side: sole(a, bind, side) for side in SIDES}
    data = bytearray(a.data)
    report = {}
    for c in doc["animations"]:
        name = c["name"]
        if not eligible(name) or (only is not None and name not in only):
            continue
        tracks = leg_tracks(a, c)
        stats = solve(
            a,
            bind,
            boots,
            tracks,
            name,
            a.get(c["samplers"][0]["input"]).ravel(),
            c["extras"]["loop"],
        )
        report[name] = {
            "penetration_before": float(max(0, -stats[:, 0].min())),
            "penetration_after": float(max(0, -stats[:, 1].min())),
            "knee_delta": float(stats[:, 2].max()),
            "ankle_angle": float(stats[:, 3].max()),
        }
        for side in SIDES:
            for part in ("UpLeg", "Leg", "Foot"):
                key = side + part, "rotation"
                vals = tracks[key]
                values = validate(vals, "rotation", len(vals) - 1, c["extras"]["loop"])
                append_track(doc, data, c, (a.names[key[0]], "rotation"), values)
    dst.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        staged = Path(tmp) / dst.name
        save(staged, doc, data)
        export(staged, dst)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    parser.add_argument("--only", action="append")
    print(json.dumps(build(**vars(parser.parse_args()))))
