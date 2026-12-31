"""Rebalance Robin's torso and fit the back harness throughout the bow sequences.

Use the smooth preview after forest_stride. The control file stores corrections
to the existing motion. The body mesh, skin weights and action clocks stay fixed.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator
from scipy.spatial.transform import Rotation, RotationSpline

import forest_draw as draw
from carryfit import subset
from forest_archery import HIGH, LEVEL, LOWER, RAISE, SHOT
from forest_arrow import ARROW, NOCK, POINT
from forest_bow_reaction import CONTACT, DEAD, DIE, PULL, pin
from forest_equip import EQUIP, STEPS, STOW
from forest_load import LOAD, UNLOAD
from guard_restore_playback import read_tracks
from halberd import prop_scale
from repair_cast import append_track, validate
from sprite_clock import game_keys
from sprite_origin import NAME as ORIGIN
from stock_playback import world_matrices

SPINE = ("Spine02", "Spine01", "Spine")
SHOTS = {SHOT: LOAD, SHOT + "Up": RAISE}
COUNTS = {EQUIP: 10, LOAD: 7, RAISE: 3, **dict.fromkeys(SHOTS, 4), PULL: 10, DIE: 8}
# The two transition ends omitted from the return belong to adjoining clips.
REPLAY = {
    STOW: (EQUIP, np.arange(8 * STEPS, STEPS - 1, -1)),
    UNLOAD: (LOAD, draw.indices(UNLOAD)),
    LOWER: (RAISE, np.arange(2 * STEPS, -1, -1)),
    LEVEL: (LOAD, [6 * STEPS]),
    HIGH: (RAISE, [2 * STEPS]),
    DEAD: (DIE, [7 * STEPS]),
}


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def fade(t, start, end):
    u = np.clip((t - start) / (end - start), 0.0, 1.0)
    return u**3 * (10.0 - 15.0 * u + 6.0 * u * u)


def balance(tr, amount):
    """Cancel opposing twists without moving either end of the spine.

    Each child pivot lies on the parent's local Y axis. Turn around that
    axis, then remove the same turn in the child's frame. This preserves
    the upper chest pose and all three lengths even during a deep bend.
    """
    axes = np.stack([tr[joint, "rotation"] for joint in SPINE], axis=1)
    twist = np.degrees(2 * np.arctan2(axes[:, :, 1], axes[:, :, 3]))
    twist = (twist + 180) % 360 - 180
    total = twist.sum(axis=1, keepdims=True)
    if np.any(abs(total) >= 180):
        raise ValueError("Ambiguous torso turn in bow motion")
    desired = total * [0.30, 0.40, 0.30]
    angles = np.cumsum(desired - twist, axis=1)[:, :2] * amount[:, None]
    changes = [
        Rotation.from_rotvec(np.outer(angle, [0.0, 1.0, 0.0]), degrees=True)
        for angle in angles.T
    ]
    for i, joint in enumerate(SPINE):
        key = joint, "rotation"
        q = Rotation.from_quat(tr[key])
        if i:
            q = changes[i - 1].inv() * q
        if i < len(changes):
            q = q * changes[i]
        tr[key] = np.where(amount[:, None] == 0, tr[key], q.as_quat()).astype("f")


def avoid_staff(tr, t, rows):
    """Lead with the elbow while passing the right fingertips by the staff."""
    delta = np.zeros((len(t), 3))
    for start, peak, end, *v in rows:
        if not (0 <= start < peak < end <= t[-1]) or len(v) != 3:
            raise ValueError("Invalid reach interval")
        u = (t - peak) / np.where(t <= peak, peak - start, end - peak)
        weight = np.where(abs(u) < 1.0, np.cos(np.pi * u / 2.0) ** 2, 0.0)
        delta += np.outer(weight, v)
    key = "RightArm", "rotation"
    old = tr[key]
    mask = np.any(delta != 0, axis=1)
    tr[key] = old.copy()
    tr[key][mask] = (
        Rotation.from_rotvec(delta[mask]) * Rotation.from_quat(old[mask])
    ).as_quat()


def reach(actor, name, tr, t, data, px):
    """Let the shoulders follow the bow forward as the chest opens."""
    amount = np.full(len(t), 0.74)
    if name == EQUIP:
        amount *= np.minimum(t / STEPS, 1.0)
    if name == PULL:
        amount += 0.22 * (1.0 - fade(t, 373, 432))
        avoid_staff(tr, t, data["elbow"])
    balance(tr, amount)
    basis = world_matrices(actor, tr)[:, actor.names["Spine"], :3, :3] * 100.0
    knots, gap = np.asarray(data["reach"]).T
    depth = PchipInterpolator(knots, gap)(t.clip(knots[0], knots[-1]))
    local = np.outer(depth, [0.0, 0.0, 1.0])
    if name in SHOTS:
        # Keep a constant world offset while the string drives the arrow.
        # The nock continues along that same line until it disappears.
        shift = basis[0, :, 2] * gap[0]
        fixed = basis.transpose(0, 2, 1) @ shift
        weight = fade(t, 21, 40)[:, None]
        local = fixed * (1.0 - weight) + local * weight
        key = NOCK, "translation"
        tr[key] = (tr[key] + np.outer(1.0 - fade(t, 48, 96), shift) / px).astype("f")
    for side in ("Left",) if name == EQUIP else ("Left", "Right"):
        key = side + "Shoulder", "translation"
        tr[key] = (tr[key] + local * 100.0 / px).astype("f")
    delta = (basis @ local[:, :, None])[:, :, 0] / px
    parts = ["Bow", "Top string", "Bottom string"]
    if name != EQUIP and name not in SHOTS:
        parts.append(NOCK)
    for part in parts:
        key = part, "translation"
        tr[key] = (tr[key] + delta).astype("f")


def sleeve(actor, tr, t, px):
    """Keep the arrow embedded in the same patch until the hand closes.

    The patch blends the arm and chest joints. Follow it during recoil,
    then draw the left shoulder toward the approaching grip. Both sides
    of the handoff coincide at pose five. Ease the shoulder back as the
    right hand takes the shaft away.
    """
    world = world_matrices(actor, tr)
    m = world[:, actor.names[ARROW]]
    delta = (pin(actor, world, px, CONTACT) + 1.3 * m[:, :3, 1]) / px - m[:, :3, 3]
    take = 5 * STEPS
    delta[take:] = delta[take]
    weight = sum(
        float(w)
        for joint, w in zip(actor.j[CONTACT], actor.w[CONTACT], strict=True)
        if actor.nodes[actor.ids[joint]].name in ("LeftShoulder", "LeftArm")
    )
    if not 0.6 < weight <= 1.0:
        raise ValueError("Unexpected skin binding at the arrow contact")
    approach = fade(t, 204, take - 1)[:, None]
    shift = -delta * approach * (1.0 - fade(t, take, 269))[:, None] / weight
    basis = world[:, actor.names["Spine"], :3, :3]
    local = np.linalg.solve(basis, shift[:, :, None])[:, :, 0]
    for node in ("Bow", "Top string", "Bottom string", "LeftShoulder", NOCK):
        key = node, "translation"
        move = shift
        if node == "LeftShoulder":
            move = local
        elif node == NOCK:
            move = delta * (1.0 - approach)
        tr[key] = (tr[key] + move).astype("f")


def equipment(tr, name, t, rows):
    """Apply local translation and rotation-vector corrections for each prop."""
    step = 6 if name == PULL else 12
    knots = np.arange(0, len(t), step)
    if np.shape(rows) != (len(knots), 12):
        raise ValueError(f"{name} needs a staff and quiver pose at each knot")
    offsets = CubicSpline(knots, rows, bc_type="natural")(t)
    offsets[knots] = rows
    if name == LOAD:
        # Keep the mouth in its pickup position until the point clears the rim.
        offsets[:, 6:] *= (1.0 - fade(t, 18, 46) + fade(t, 74, 108))[:, None]
    for node, delta in zip(
        ("Staff", "Quiver mount"), np.split(offsets, 2, axis=1), strict=True
    ):
        move, spin = np.split(delta, 2, axis=1)
        key = node, "translation"
        tr[key] = (tr[key] + move).astype("f")
        key = node, "rotation"
        r = Rotation.from_rotvec(spin) * Rotation.from_quat(tr[key])
        tr[key] = np.where(
            np.any(delta != 0, axis=1)[:, None], r.as_quat(), tr[key]
        ).astype("f")


def staff(tr, times, samples):
    """Interpolate the shaft in seconds through the poses and clearance samples."""
    ids = np.asarray(samples)
    if (
        ids.ndim != 1
        or ids.dtype.kind not in "iu"
        or np.any(np.diff(ids) <= 0)
        or not np.isin(np.arange(0, len(times), STEPS), ids).all()
        or ids[-1] != len(times) - 1
    ):
        raise ValueError("Staff path must visit every game pose in order")
    for kind in ("rotation", "translation"):
        key = "Staff", kind
        x = tr[key]
        if kind == "rotation":
            spline = RotationSpline(times[ids], Rotation.from_quat(x[ids]))
            values = spline(times).as_quat()
            values[(values * x).sum(axis=1) < 0] *= -1.0
        else:
            values = CubicSpline(times[ids], x[ids], bc_type="natural")(times)
        values[ids] = x[ids]
        tr[key] = values.astype("f")


def adjust(actor, name, times, tr, data, px):
    t = np.arange(len(times))
    if name != DIE:
        reach(actor, name, tr, t, data, px)
    if name == PULL:
        sleeve(actor, tr, t, px)
    equipment(tr, name, t, data["motion"])
    staff(tr, times.astype(float), data["staffSamples"])
    # Correct a single 3D registration point for all facings. This marker
    # affects the sprite projection, leaving the planted boots in place.
    poses = t[::STEPS]
    delta = PchipInterpolator(poses, data["offsets"])(t)
    delta[poses] = data["offsets"]
    key = ORIGIN, "translation"
    tr[key] = (tr[key].astype(float) - delta / px).astype("f")


def join(tr, i, donor, j):
    """Make shared poses exact down to the last floating-point bit.

    Two close rotations can send the same triangle to opposite sides of a
    pixel boundary. Copy the common endpoint with the local quaternion sign.
    A hidden projectile can have a different parent or be in flight.
    """
    hidden = not np.any(tr[ARROW, "scale"][i])
    for key, values in tr.items():
        if hidden and key[0] in (ARROW, NOCK, POINT):
            continue
        x = donor[key][j]
        if key[1] == "rotation" and values[i] @ x < 0:
            x = -x
        if np.max(abs(values[i] - x)) > 2.0e-6:
            raise ValueError(f"Different endpoints for {key}")
        values[i] = x


def build(src, dst):
    if src.resolve() == dst.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the input rig intact")
    actor, doc = subset(src, ())
    extras = doc["asset"].setdefault("extras", {})
    if "forestHarness" in extras:
        raise ValueError("Bow harness has already been fitted")
    px = prop_scale(actor, "RobinHood")
    clips = {c["name"]: c for c in doc["animations"]}
    data = controls()
    if data.keys() != COUNTS.keys():
        raise ValueError("Unexpected harness control set")
    binary = bytearray(actor.data)
    prepared = {}
    for name in (*COUNTS, *REPLAY):
        clip = clips[name]
        times, source, _ = read_tracks(actor, clip)
        if name in REPLAY:
            base, indices = REPLAY[name]
            n = len(indices)
        else:
            n = (COUNTS[name] - 1) * STEPS + 1
        if (
            not np.array_equal(
                game_keys(clip["extras"], times), np.r_[np.arange(0, n, STEPS), n]
            )
            or len(times) != n + 1
        ):
            raise ValueError(f"Unexpected {name} timing. Use the smooth bow animations")
        if name in REPLAY:
            tr = {k: v[indices] for k, v in prepared[base].items()}
        else:
            tr = {k: v[:-1].copy() for k, v in source.items()}
            adjust(actor, name, times[:-1], tr, data[name], px)
            for key, values in tr.items():
                if not np.array_equal(values, source[key][:-1]):
                    closed = np.concatenate((values, values[-1:]))
                    tr[key] = validate(closed, key[1], n, clip["extras"]["loop"])[:-1]
            if name == LOAD:
                join(tr, 0, prepared[EQUIP], -1)
            if name == RAISE:
                join(tr, 0, prepared[LOAD], -1)
            if name in SHOTS:
                join(tr, 0, prepared[SHOTS[name]], -1)
            if name in SHOTS or name == PULL:
                join(tr, -1, prepared[LOAD], 0)
            prepared[name] = tr
        for (node, kind), v in tr.items():
            closed = np.concatenate((v, v[-1:]))
            if not np.array_equal(closed, source[node, kind]):
                append_track(doc, binary, clip, (actor.names[node], kind), closed)
    extras["forestHarness"] = 1
    draw.pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
