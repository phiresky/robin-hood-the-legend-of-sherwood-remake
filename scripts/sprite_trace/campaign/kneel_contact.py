"""Ground folded legs after foot_heading without moving the hips or changing key times.

Fit the boot and shin surfaces together in game pixels. Only rotations on the
existing leg chains change. Solve once at the native poses, then apply those
corrections to the existing playback samples. Use --playback to repair interpolation dips too.
Independent hems need a cloth pass.
"""

import argparse
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from typing import NamedTuple

import foot_heading
import numpy as np
from batches import height, reference_height
from carryfit import subset
from cast_export import export, game_keys
from guard_restore_playback import insert, midpoint, write_tracks
from leg_posture import SIDES, degrees, ease, leg_tracks, orientation, transpose
from repair_cast import append_track, save, validate
from scipy.sparse import csr_matrix
from scipy.spatial.transform import Rotation
from stock_playback import world_matrices


def eligible(name):
    return "Crouch" in name and foot_heading.eligible(name)


def resting(name):
    return "WaitingCrouched" in name or name in {
        "ExtractingArrowCrouched",
        "TakingCrouched",
        "SearchingCrouched",
    }


def skin_rows(a, vertices):
    """Fold skin weights into homogeneous vertex positions for repeated projections."""
    slots = a.j[vertices].astype(int) * 4
    cols = (slots[..., None] + np.arange(4)).ravel()
    data = (a.w[vertices, :, None] * a.coords[vertices, None, :]).ravel()
    rows = np.arange(len(vertices) + 1) * slots.shape[1] * 4
    return csr_matrix((data, cols, rows), shape=(len(vertices), len(a.ids) * 4))


def skin(rows, matrices):
    columns = matrices[:, :, :3, :].transpose(1, 3, 0, 2).reshape(rows.shape[1], -1)
    return (rows @ columns).reshape(rows.shape[0], len(matrices), 3).transpose(1, 0, 2)


class Leg(NamedTuple):
    joints: list
    rows: csr_matrix
    descendants: np.ndarray
    weights: np.ndarray
    boot: int


def leg(a, bind, side):
    chain = [a.names[side + x] for x in ("UpLeg", "Leg", "Foot", "ToeBase")]
    for parent, child in zip([a.names["Hips"]] + chain[:-1], chain, strict=True):
        if child not in a.nodes[parent].children:
            raise ValueError(f"{side}: expected a direct biped chain")

    def descendants(i):
        yield i
        for child in a.nodes[i].children:
            yield from descendants(child)

    masks = np.stack([np.isin(a.ids, list(descendants(i))) for i in chain[:3]])
    weights = (a.w[None] * masks[:, a.j]).sum(-1)
    boot = weights[2] > 0.55
    # The kneecap can be weighted to both the thigh and shin.
    below_knee = a.v[:, 1] < bind[chain[1], 1, 3] + 0.025 * np.ptp(a.v[:, 1])
    shin = (weights[0] > 0.65) & below_knee & ~boot
    if not boot.any() or not shin.any():
        raise ValueError(f"{side}: missing boot or shin skin")
    vertices = np.r_[np.flatnonzero(boot), np.flatnonzero(shin)]
    return Leg(
        chain, skin_rows(a, vertices), masks, weights[:, vertices], int(boot.sum())
    )


def levers(world, matrices, limb, px):
    """Express skinned vertices as a sum of three independently rotated levers.

    For each pivot, first measure the contribution of the entire subtree.
    Subtract the child's contribution so the child can turn independently.
    A world rotation R moves a lever v by (R - I) v. This also accounts for
    the ankle moving when the thigh rotates, even on a fully toe-weighted shoe.
    """
    pivots = world[:, limb.joints][:, :, :3, 3] * px
    segments = np.diff(pivots, axis=1)
    points = skin(limb.rows, matrices)
    arms = []
    for i, mask in enumerate(limb.descendants):
        moved = skin(limb.rows, matrices * mask[None, :, None, None])
        arms.append(moved - limb.weights[i][None, :, None] * pivots[:, None, i])
    arms = np.stack([arms[0] - arms[1], arms[1] - arms[2], arms[2]], axis=2)
    # Keep the actual knee joint above the plane even on a thin-skinned leg.
    knee = np.zeros((len(world), 1, 3, 3))
    knee[:, 0, 0] = segments[:, 0]
    return (
        segments,
        np.concatenate([arms, knee], axis=1),
        np.column_stack([points[:, :, 1], pivots[:, 1, 1]]),
        points,
    )


def hand_patches(a):
    """Split each posed hand into three smaller contact regions along its long axis."""
    for side in SIDES:
        ids = [
            i
            for i in a.ids
            if a.nodes[i].name == side + "Hand"
            or (a.nodes[i].name or "").startswith(side + "Curl")
        ]
        vertices = np.flatnonzero(
            (a.w * np.isin(np.asarray(a.ids)[a.j], ids)).sum(1) > 0.55
        )
        if len(vertices) < 3:
            raise ValueError(f"{side}: missing hand surface")
        v = a.v[vertices]
        axis = np.linalg.eigh(np.cov(v.T))[1][:, -1]
        for patch in np.array_split(vertices[np.argsort(v @ axis)], 3):
            yield skin_rows(a, patch)


def clearance(patches, matrices, points, arms):
    # Preserve the side of the leg facing each palm. If the hand is already
    # touching, discourage further penetration without displacing the hand.
    offsets, normals, rows = [], [], []
    frame = np.arange(len(points))
    for patch in patches:
        surface = skin(patch, matrices)
        center = surface.mean(1, keepdims=True)
        radius = np.quantile(np.linalg.norm(surface - center, axis=2), 0.9, axis=1)
        delta = points - center
        distance = np.linalg.norm(delta, axis=2)
        idx = distance.argmin(1)
        near = distance[frame, idx]
        offsets.append(np.minimum(0.07, radius + 0.12 - near))
        normals.append(delta[frame, idx] / near.clip(min=0.05)[:, None])
        rows.append(arms[frame, idx])
    return tuple(np.stack(v, axis=1) for v in (offsets, normals, rows))


def expand(values, times, keys, loop):
    """Interpolate corrections in seconds without resampling the source animation."""
    closed = np.vstack([values, values[0 if loop else -1]])
    return np.column_stack([np.interp(times, times[keys], v) for v in closed.T])


def toe_bend(boot_y, pitch, drop, times, loop):
    # The folded boot bears weight on the forefoot. Leave the passing foot
    # and flat front sole alone, and never bend a reversed toe farther back.
    bend = np.clip(pitch - 0.10, 0, 0.64) * ease((1.7 - pitch) / 0.4)
    bend *= ease((-boot_y - 0.2) / 2.8) * ease(drop / 5.0 + 0.3)
    closed = np.r_[bend, bend[0 if loop else -1]]
    return (foot_heading.weights(times, loop) @ closed)[:-1]


def fold_toes(a, bind, world, limbs, tracks, px, times, keys, loop):
    native = world[keys[:-1]]
    matrices = (native[:, a.ids] @ a.inv) * px
    for side, limb in limbs.items():
        h, k, p, t = limb.joints
        boot_y = skin(limb.rows, matrices)[:, : limb.boot, 1].min(1)
        toe = orientation(world[:, t]) @ orientation(bind[t]).T
        pitch = np.arctan2(-toe[:, 1, 2], toe[:, 1, 1])[keys[:-1]]
        drop = (native[:, h, 1, 3] - native[:, k, 1, 3]) * px
        bend = toe_bend(boot_y, pitch, drop, times[keys], loop)
        if bend.max() < 0.01:
            continue
        angle = expand(bend[:, None], times, keys, loop)
        target = (
            toe @ Rotation.from_euler("x", -angle).as_matrix() @ orientation(bind[t])
        )
        local = transpose(orientation(world[:, p])) @ target
        tracks[side + "ToeBase", "rotation"] = Rotation.from_matrix(local).as_quat()


def rotations(values):
    """Tilt each segment around the horizontal world axes."""
    x = values[..., 0::2]
    vectors = np.stack([x, np.zeros_like(x), values[..., 1::2]], axis=-1)
    return (
        Rotation.from_rotvec(vectors.reshape(-1, 3))
        .as_matrix()
        .reshape(values.shape[:-1] + (3, 3, 3))
    )


def angles(pose):
    return degrees(transpose(pose[..., :2, :, :]) @ pose[..., 1:, :, :])


def temporal_prior(pose, times, loop, rest):
    # Smooth corrections across the loop seam, with a weaker bias against
    # sudden turns in the motion itself. Long holds use the actual key times.
    n = len(pose)
    steps = n if loop else n - 1
    diff = np.roll(np.eye(n), -1, axis=0)[:steps] - np.eye(n)[:steps]
    rate = (0.10 / np.diff(times)[:steps]).clip(0.45, 1.3)
    diff *= rate[:, None]
    delta = np.roll(pose, -1, axis=0) @ transpose(pose)
    change = Rotation.from_matrix(delta.reshape(-1, 3, 3)).as_rotvec().reshape(n, 3, 3)
    baseline = change[:steps, :, [0, 2]].reshape(steps, 6) * rate[:, None]
    strength = [11, 14, 12, 16, 16, 20] if rest else [10, 13, 10, 14, 12, 16]
    weights = np.diag(np.square(strength))
    return np.kron(diff.T @ diff, weights), (diff.T @ baseline @ weights).ravel() * (
        0.25 if rest else 0.04
    )


def lowest(y, boot):
    return np.column_stack([y[:, :boot].min(1), y[:, boot:].min(1)])


def contact_gradient(y, arms, boot):
    # A single lowest vertex can jump from heel to toe, rocking an otherwise
    # flat boot. Keep the true floor residual and average its nearby gradients.
    minima = lowest(y, boot)
    active = []
    for i, region in enumerate((slice(0, boot), slice(boot, None))):
        alpha = np.exp(-(y[:, region] - minima[:, i, None]) / 0.20)
        alpha /= alpha.sum(1, keepdims=True)
        active.append(np.einsum("tv,tvij->tij", alpha, arms[:, region]))
    return minima, np.stack(active, 1)


def next_contacts(a, doc, active, px):
    """Preserve large toe-to-pelvis changes when leaving a kneel for a wall."""
    markers = [a.names[s + "ToeBase"] for s in SIDES]

    def relative(world):
        return (world[markers, :3, 3] - world[a.names["Hips"], :3, 3]) * px

    result = {}
    if "WaitingCrouched" not in active:
        return result
    wait = next(c for c in doc["animations"] if c["name"] == "WaitingCrouched")
    times = a.get(wait["samplers"][0]["input"]).ravel()
    last = game_keys(wait["extras"], times)[-2]
    start = world_matrices(a, leg_tracks(a, wait))[last]
    base = relative(start)
    for c in doc["animations"]:
        if c["name"] in active or not c["name"].startswith("TransitionWaitingCrouched"):
            continue
        end = world_matrices(a, leg_tracks(a, c))[0]
        target = relative(end)
        delta = base - target
        reach = np.linalg.norm(delta, axis=1).max()
        if reach > 10:
            for side, marker, v in zip(SIDES, markers, delta, strict=True):
                thigh = a.names[side + "UpLeg"]
                root = a.names["Hips"]
                error = (
                    orientation(start[thigh])
                    @ orientation(end[thigh]).T
                    @ orientation(end[root])
                    @ orientation(start[root]).T
                )
                result.setdefault(marker, []).append(
                    (v, reach, error, max(113.0, degrees(error) + 2.0))
                )
    return result


def fit(
    bind,
    world,
    matrices,
    limb,
    patches,
    px,
    times=None,
    loop=False,
    rest=False,
    limits=(),
    *,
    motion=None,
):
    segments, arms, y, points = levers(world, matrices, limb, px)
    joints = limb.joints[:3]
    pose = orientation(world[:, joints]) @ transpose(orientation(bind[joints]))
    count = len(world)
    start = lowest(y, limb.boot)
    floor = -0.19 if motion is None else -0.26
    target = np.maximum(start, floor)
    if rest:
        # Only pull a hovering foot to the ground during a stationary kneel.
        above = np.maximum(target[:, 0], 0)
        target[:, 0] -= above * (1 - ease((above - 2.9) / 1.2))
    if np.max(abs(start - target)) < (0.32 if motion is None else 0.22):
        return None

    gap, normals, protect = clearance(patches, matrices, points, arms)
    smooth, prior = (
        temporal_prior(pose, times, loop, rest) if motion is None else motion
    )
    upper = np.radians(np.maximum(angles(pose), [150, 59.7]))
    planted = (
        ease((-segments[:, 1, 1] - 2) / 4)
        * ease((pose[:, 2, 1, 1] - 0.65) / 0.25)
        * rest
    )
    pressure = np.where(start < 0.45, 8.0, 0.5)
    pressure[:, 0] = np.where(target[:, 0] < 0.5, 10.0, 2.0)
    drift_cost = np.array([[1.0, 0.75, 0.9], [0.8, 0.55, 0.72], [0.6, 0.4, 0.55]])

    def update(x):
        current = rotations(x)
        levels = y + np.einsum("tvij,tij->tv", arms, current[:, :, 1, :] - [0, 1, 0])
        actual, active = contact_gradient(levels, arms, limb.boot)

        def residual(trial):
            rotation = rotations(trial)
            moved = rotation @ pose[:, None]
            change = rotation - np.eye(3)
            rise = np.einsum(
                "tkij,tmij->tmk",
                active,
                rotation[:, :, :, 1, :] - current[:, None, :, 1, :],
            )
            drift = ((change @ segments[:, None, :, :, None])[..., 0]).cumsum(2)
            space = np.einsum(
                "tmiab,tkib,tka->tmk", change, protect, normals, optimize=True
            )
            excess = np.radians(angles(moved)) - upper[:, None]
            boundary = []
            for offset, radius, error, max_bend in limits:
                boundary.extend(
                    [
                        np.maximum(
                            0,
                            np.linalg.norm(
                                drift[:, :, 2] + offset, axis=-1, keepdims=True
                            )
                            - radius,
                        )
                        * 18,
                        np.maximum(0, degrees(rotation[:, :, 0] @ error) - max_bend)[
                            ..., None
                        ],
                    ]
                )
            return np.concatenate(
                [
                    *boundary,
                    (actual[:, None] + rise - target[:, None]) * pressure[:, None],
                    trial * [3, 4, 3, 5, 3, 5],
                    (trial[..., 2:] - trial[..., :4]) * [4, 7, 3, 5],
                    (drift * drift_cost).reshape(count, trial.shape[1], -1),
                    moved[:, :, 2, 1, :][:, :, [0, 2]] * planted[:, None, None] * 10,
                    np.logaddexp(0.0, excess / 0.008) * 0.8,
                    np.maximum(gap[:, None] - space, 0) * 6,
                ],
                axis=-1,
            )

        # Damped Gauss-Newton on all native keys. Only the six small tilt
        # parameters need finite differences. Skinning is outside the loop.
        step = 1e-4
        probe = np.vstack([np.zeros(6), np.eye(6) * step])
        values = residual(x[:, None] + probe)
        jt = (values[:, 1:] - values[:, :1]) / step
        matrix = smooth.copy().reshape(count, 6, count, 6)
        frames = np.arange(count)
        matrix[frames, :, frames, :] += jt @ transpose(jt) + np.eye(6) * 4
        rhs = -(jt @ values[:, 0, :, None]).ravel() - smooth @ x.ravel() - prior
        return np.linalg.solve(matrix.reshape(len(rhs), -1), rhs).reshape(count, 6)

    x = np.zeros((count, 6))
    for _ in range(16):
        delta = update(x)
        step = np.minimum(0.5, 0.12 / np.abs(delta).max(1).clip(min=1e-10))
        x = np.clip(x + delta * step[:, None], -0.625, 0.625)
    return x


def contacts(a, world, limbs, px):
    matrices = (world[:, a.ids] @ a.inv) * px
    result = []
    for limb in limbs.values():
        level = skin(limb.rows, matrices)[:, :, 1]
        knee = world[:, limb.joints[1], 1, 3] * px
        result.append(lowest(np.column_stack([level, knee]), limb.boot))
    return np.stack(result, axis=1)


def solve(a, bind, limbs, patches, tracks, name, px, times, keys, loop, limits=None):
    original = world_matrices(a, tracks)
    fold_toes(a, bind, original, limbs, tracks, px, times, keys, loop)
    world = world_matrices(a, tracks)
    native = world[keys[:-1]]
    matrices = (native[:, a.ids] @ a.inv) * px
    for limb in limbs.values():
        values = fit(
            bind,
            native,
            matrices,
            limb,
            patches,
            px,
            times[keys],
            loop,
            resting(name),
            (limits or {}).get(limb.joints[-1], ()),
        )
        if values is None:
            continue
        joints = limb.joints[:3]
        correction = rotations(expand(values, times, keys, loop))
        pose = correction @ orientation(world[:, joints])
        parent = orientation(world[:, a.names["Hips"]])
        for i, joint in enumerate(joints):
            local = transpose(parent) @ pose[:, i]
            tracks[a.nodes[joint].name, "rotation"] = Rotation.from_matrix(
                local
            ).as_quat()
            parent = pose[:, i]

    before = contacts(a, original, limbs, px)
    after = contacts(a, world_matrices(a, tracks), limbs, px)
    return {
        "boot_min_px": [float(v[:, :, 0].min()) for v in (before, after)],
        "shin_min_px": [float(v[:, :, 1].min()) for v in (before, after)],
        "boot_max_px": [float(v[:, :, 0].max()) for v in (before, after)],
    }


def motion_prior(times, rows, points):
    """Limit added acceleration and avoid a new knee snap between fixed poses."""
    rate = np.clip(0.014 / np.diff(times), 0.45, 2)
    diff = np.diff(np.eye(len(times)), axis=0) * rate[:, None]
    speed = diff[:, rows]
    accel = np.diff(speed, axis=0)
    smooth = np.kron(
        speed.T @ speed, np.diag(np.square([10, 14, 9, 10, 7, 10]))
    ) + np.kron(accel.T @ accel, np.eye(6) * 120)
    # First-order displacement of each downstream joint in response to a
    # small tilt about the world X or Z axis through the preceding pivot.
    segments = np.diff(points[rows], axis=1)
    linear = np.cross(np.eye(3)[[0, 2]], segments[:, :, None, :])
    derivative = np.einsum("ab,tbki->taibk", np.tri(3), linear).reshape(len(rows), 9, 6)
    weight = np.repeat([2.8, 1.3, 1.1], 3)
    jacobian = np.einsum("st,tkm,k->sktm", speed, derivative, weight).reshape(
        -1, 6 * len(rows)
    )
    velocity = ((diff @ points[:, 1:].reshape(len(times), 9)) * weight).ravel()
    return smooth + jacobian.T @ jacobian, jacobian.T @ velocity


def refine(a, bind, limbs, patches, tracks, px, interpolation, times, game):
    """Raise dipping soles between game poses, locking all native samples."""
    game_times = times[game]

    def midpoints(tr):
        return {
            k: midpoint(v, k[1] == "rotation", interpolation[k]) for k, v in tr.items()
        }

    def interleave(tr, mid, selected):
        return {k: insert(v, mid[k], selected) for k, v in tr.items()}

    def floor(tr):
        return contacts(a, world_matrices(a, tr), limbs, px).min(axis=2)

    # A heel can catch the ground well before mid-stride. Test both quarter
    # points too. Ignore small dips next to an already low locked endpoint.
    orig = floor(tracks)
    middle = midpoints(tracks)
    low = floor(middle)
    check = interleave(tracks, middle, np.ones(len(low), dtype=bool))
    quarter = floor(midpoints(check))
    trough = np.minimum(low, np.minimum(quarter[::2], quarter[1::2]))
    needs = (trough < -0.61) & (trough < np.minimum(orig[:-1], orig[1:]) - 0.10)
    selected = needs.any(1) & (np.diff(times) > 0.012)

    # A dense input may already contain the lowest sample between two game
    # poses. Adjust those samples on their existing clock whenever possible.
    active = orig < -0.61
    active[game] = False
    active[:-1] |= needs
    if not active.any():
        return times, tracks
    interval = np.searchsorted(game_times, times, side="right") - 1
    tr = tracks.copy()
    if selected.any():
        tr = interleave(tr, middle, selected)
        times = insert(times, 0.5 * (times[:-1] + times[1:]), selected)
        # One game tick is too short to fit three independent changes.
        second = np.repeat(selected, 1 + selected) & (np.diff(times) > 0.026)
        if second.any():
            tr = interleave(tr, midpoints(tr), second)
            times = insert(times, 0.5 * (times[:-1] + times[1:]), second)
    free = ~np.isin(times, game_times)
    spans = np.searchsorted(game_times, times, side="right") - 1
    world = world_matrices(a, tr)
    for i, limb in enumerate(limbs.values()):
        rows = np.flatnonzero(free & np.isin(spans, interval[active[:, i]]))
        if not len(rows):
            continue
        w = world[rows]
        joints = limb.joints[:3]
        matrices = (w[:, a.ids] @ a.inv) * px
        prior = motion_prior(times, rows, world[:, limb.joints][:, :, :3, 3] * px)
        values = fit(bind, w, matrices, limb, patches, px, motion=prior)
        if values is None:
            continue
        pose = rotations(values) @ orientation(w[:, joints])
        parent = orientation(w[:, a.names["Hips"]])
        for j, bone in enumerate(joints):
            key = a.nodes[bone].name, "rotation"
            if key not in tr or interpolation[key] != "LINEAR":
                raise ValueError(f"Unsupported interpolated leg {key[0]}")
            target = Rotation.from_matrix(transpose(parent) @ pose[:, j]).as_quat()
            values = tr[key].copy()
            target[np.sum(target * values[rows], axis=1) < 0] *= -1
            values[rows] = target
            tr[key] = values
            parent = pose[:, j]
    return times, tr


def write_playback(a, doc, data, clip, times, original, clock, tracks):
    def references():
        indices = [clip["samplers"][0]["input"]]
        indices.extend(s["output"] for s in clip["samplers"])
        return [doc["accessors"][i] for i in indices]

    before = references()
    count = write_tracks(a, doc, data, clip, times, original, clock, tracks)
    # Keep explicit normalization flags and field order. Native repacking
    # should deduplicate the same tracks with and without the added poses.
    for source, dest in zip(before, references(), strict=True):
        if source is dest:
            continue
        merged = source.copy()
        for key in ("byteOffset", "min", "max"):
            if key not in dest:
                merged.pop(key, None)
        merged.update(dest)
        dest.clear()
        dest.update(merged)
    return count


def build(src, dst, only=None, *, playback=False):
    if src.resolve() == dst.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the motion source intact")
    a, doc = subset(src, ())
    actions = [
        c
        for c in doc["animations"]
        if eligible(c["name"]) and (only is None or c["name"] in only)
    ]
    if only is not None and set(only) - {c["name"] for c in actions}:
        raise ValueError("Missing or unsupported crouch action")
    dst.parent.mkdir(exist_ok=True, parents=True)
    if not actions:
        copyfile(src, dst)
        return {}
    if src.stem.startswith("Knight") or any(side + "Hem1" in a.names for side in SIDES):
        if only is not None:
            raise ValueError(
                "This solver needs unmounted legs without an independent hem"
            )
        copyfile(src, dst)
        return {"skipped": "Requires stirrup or hem constraints"}
    bank = src.stem
    if "KHR_materials_variants" in doc.get("extensions", {}):
        bank = doc["extensions"]["KHR_materials_variants"]["variants"][0]["name"]
    px = height(bank) / reference_height(doc["asset"].get("extras"), np.ptp(a.v[:, 1]))
    bind = a.transforms()
    limbs = {side: leg(a, bind, side) for side in SIDES}
    patches = list(hand_patches(a))
    neighbors = next_contacts(a, doc, {c["name"] for c in actions}, px)
    data = bytearray(a.data)
    report = {}
    for clip in actions:
        name = clip["name"]
        times = a.get(clip["samplers"][0]["input"]).ravel()
        keys = game_keys(clip["extras"], times)
        loop = clip["extras"]["loop"]
        tracks = leg_tracks(a, clip)
        original = tracks.copy()
        report[name] = solve(
            a,
            bind,
            limbs,
            patches,
            tracks,
            name,
            px,
            times,
            keys,
            loop,
            neighbors if name == "WaitingCrouched" else None,
        )
        for key, values in tracks.items():
            if values is not original.get(key):
                tracks[key] = validate(values, "rotation", len(times) - 1, loop)
                append_track(
                    doc, data, clip, (a.names[key[0]], "rotation"), tracks[key]
                )
        if playback:
            interpolation = {
                (
                    a.nodes[channel["target"]["node"]].name,
                    channel["target"]["path"],
                ): clip["samplers"][channel["sampler"]].get("interpolation", "LINEAR")
                for channel in clip["channels"]
            }
            clock, refined = refine(
                a, bind, limbs, patches, tracks, px, interpolation, times, keys
            )
            game_keys(clip["extras"], clock)
            report[name]["playback_insertions"] = write_playback(
                a, doc, data, clip, times, tracks, clock, refined
            )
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
    parser.add_argument(
        "--playback",
        action="store_true",
        help="Correct interpolated contacts while retaining all game poses.",
    )
    print(json.dumps(build(**vars(parser.parse_args()))))
