"""Restore matching poses and weapon events in Marian's native attack clips.

Each repeated pose is checked against all 16 anchored source images before it
is copied. A few turns need new weapon solves on selected torso and leg poses
to keep the costume facing the right way during a strike.
"""

import numpy as np
from marian_cloak_fit import PIXELS_PER_METRE
from marian_cloak_hands import BOW_BRACE, BOW_LIMB, parallel
from marian_cloak_mesh import unit
from reconstruct_score import _reference
from scipy.ndimage import gaussian_filter1d
from scipy.spatial.transform import Rotation
from stock_playback import world_matrices

LOW = "StrikingLowRightSmalltalk"
HIT = "HittingTarget"
EXECUTE = "ExecutingSword"
RISE = "StandingUpBow"
PARRY = "ParryingLowSword"

# (clip, native key) in the unmodified costume. The caller retains the
# destination's wait times, action markers and loop flag.
MATCHES = {
    HIT: {4: (LOW, 3), 5: (LOW, 3), 6: (LOW, 5)},
    LOW: {4: (LOW, 3)},
    EXECUTE: {k: (HIT, k - 4) for k in range(4, 8)},
    RISE: {k: ("TransitionEquipBow", k) for k in range(6, 10)},
    "FallingBackBow": {6: ("BeingUnconsciousBow", 0)},
    "StrikingRightSword": {5: ("StrikingRoundRightSword", 9)},
    "StrikingLeftSword": {
        3: ("StrikingRoundLeftSword", 4),
        5: ("StrikingRoundLeftSword", 9),
    },
    "TransitionWaitingSwordParryingSword": {2: ("ParryingSword", 0)},
    "TransitionParryingSwordWaitingSword": {0: ("ParryingSword", 0)},
    PARRY: {0: ("ParryingSword", 0), 4: (PARRY, 3)},
}

# These nearby stances supply the lower body. Refit the sword arm to the
# measured blade or move the bow onto the transplanted wrist below.
STANCE = {
    RISE: {2: ("StandingUp", 2), 3: ("StandingUp", 2)},
    EXECUTE: {
        1: ("WaitingSword", 0),
        2: ("WaitingSword", 0),
        3: ("ParryingLeftSmalltalk", 2),
        8: (LOW, 2),
        9: (LOW, 2),
        10: ("ParryingLowRightSmalltalk", 3),
        11: ("ParryingLowRightSmalltalk", 5),
    },
    "ParryingLowLeftSmalltalk": {2: ("ParryingLowLeftSmalltalk", 1)},
}

# Hilt xyz and blade tip xyz from the anchored profiles, in native pixels.
CONTACT = [4, 17, 27, -4, 23, 47]
RECOVER = [0, 24, 25, -5, 36, 41]
STAB = [7, 21, 23, 11, 27, 42]
TRACES = {
    PARRY: {
        2: [-8, 41, 15, 6, 56, 12],
        3: [-9, 43, 16, -2, 62, 26],
        4: [-9, 43, 16, -2, 62, 26],
        5: [-9, 42, 16, -1, 59, 26],
    },
    LOW: {3: CONTACT, 4: CONTACT, 5: RECOVER},
    HIT: {4: CONTACT, 5: CONTACT, 6: RECOVER},
    EXECUTE: {
        1: [-3, 30, 17, -23, 40, 20],
        2: [-5, 28, 15, -26, 26, 10],
        3: [-10, 27, 3, -24, 19, -6],
        8: STAB,
        9: STAB,
        10: [15, 21, 12, 30, 29, 25],
        11: [11, 22, 17, 24, 33, 31],
    },
    "ParryingLowLeftSmalltalk": {2: [-2, 30, 11, 16, 23, 22]},
}

# Root displacements recovered from the 16 anchored foreground centroids.
WINDUP = [(-1.5, 0, -2.5), (-1, 0, -2), (0, 0, -2), (0, 0, -1)]
STRIDE = (0, 0, 3)
SHIFTS = {
    PARRY: {2: (1, 3, 1), 3: (1.5, 9.5, 2), 4: (1.5, 9.5, 2), 5: (1.5, 3.8, 2.4)},
    LOW: {2: (0, 0, 2), 3: STRIDE, 4: STRIDE, 5: STRIDE},
    HIT: {**dict(enumerate(WINDUP)), 4: STRIDE, 5: STRIDE, 6: STRIDE},
    EXECUTE: {
        **dict(enumerate(WINDUP, 4)),
        8: STRIDE,
        9: STRIDE,
        10: (2, 0, 1.5),
        11: (1, 0, 1.5),
    },
    RISE: {2: (2, 2, 0.3), 3: (1.7, 2.3, -1.9), 4: (0, 0, 2.5), 5: (0, 0, 2)},
}

# Degrees about the grip axis on unloaded bows. Test local y-lines against
# the skinned mesh and choose a continuous series of angles that clears the
# body. The mapped stances and their motion timing remain unchanged.
ROLL = {
    "TransitionEquipBow": [0, 0, 0, -10, -15, 10, -15, 25, 10, 0],
    "TransitionUnequipBow": [10, 25, -15, 10, -15, -10, 0, 0],
    "StandingUpBow": [-10, -15, -30, -35, -20, -10, -5, 30, 15, 0],
    "DyingBow": [-25, -20, -15, -15, -20, -35, -55, -50],
    "BeingDeadBow": [-50],
    "FallingBackBow": [25, 60, 55, 50, 80, 115, 60],
    "ExtractingArrowBow": [-75, -70, -70, -70, -80, -95, -110, -115, -110, -105],
}


def turn_bow(label, full, track):
    """Move both string halves with the bow while preserving the wrist axis."""
    values = ROLL[label]
    if len(full["Bow", "rotation"]) != len(values) + 1:
        raise ValueError(f"Unexpected bow timing in {label}")
    idx = np.flatnonzero(values)
    angle = np.deg2rad(np.array(values)[idx])
    prev = Rotation.from_quat(full["Bow", "rotation"][idx])
    turn = prev * Rotation.from_rotvec(angle[:, None] * [0, 1, 0]) * prev.inv()
    center = full["Bow", "translation"][idx]
    for part in ("Bow", "Top string", "Bottom string"):
        key = (part, "rotation")
        track(key)[idx] = (turn * Rotation.from_quat(full[key][idx])).as_quat()
        if part != "Bow":
            key = (part, "translation")
            track(key)[idx] = center + turn.apply(full[key][idx] - center)


def same(view_a, view_b):
    rgb, mask, x, y = view_a
    color, visible, u, v = view_b
    return (
        (x, y) == (u, v)
        and np.array_equal(mask, visible)
        and np.array_equal(rgb[mask], color[visible])
    )


def prepare(a, d):
    """Snapshot immutable donors before writing any new animation channels."""
    clips = {c["name"]: c for c in d["animations"]}

    def view(label, k, i):
        return _reference("LadyMarian", clips[label]["extras"]["actionId"], i, k)

    donors = {}
    for table in (MATCHES, STANCE):
        for label, frames in table.items():
            for k, (src, j) in frames.items():
                if table is MATCHES and not all(
                    same(view(label, k, i), view(src, j, i)) for i in range(16)
                ):
                    raise ValueError(f"{label} frame {k} differs from {src} frame {j}")
                if table is STANCE and label != RISE and k not in TRACES[label]:
                    raise ValueError("Missing new grip target")
                raw = clips[src]
                tracks = {
                    (
                        a.nodes[channel["target"]["node"]].name,
                        channel["target"]["path"],
                    ): a.get(raw["samplers"][channel["sampler"]]["output"])[j].copy()
                    for channel in raw["channels"]
                }
                donors.setdefault(label, {})[k] = tracks
    return donors


def brace(origin, knee, ankle, goal):
    """Solve an ankle target on the two-bone reach sphere with a fixed knee pole."""
    upper = np.linalg.norm(knee - origin)
    lower = np.linalg.norm(ankle - knee)
    if (
        min(upper, lower) < 0.003
        or min(np.linalg.norm(goal - origin), np.linalg.norm(ankle - origin)) < 1.0e-7
    ):
        raise ValueError("Degenerate leg geometry")
    line = unit(goal - origin)
    reach = np.clip(
        np.linalg.norm(goal - origin), abs(upper - lower) + 0.002, upper + lower - 0.002
    )
    end = origin + reach * line
    axis = unit(ankle - origin)
    pole = knee - origin - axis * ((knee - origin) @ axis)
    if np.linalg.norm(pole) < 1.0e-7:
        # A fully extended leg has no preferred bend axis.
        transverse = np.eye(3)[np.argmin(np.abs(axis))]
        pole = transverse - axis * (transverse @ axis)
    pole = unit(pole)
    pole = parallel(axis, line).apply(pole)
    along = (reach * reach + upper * upper - lower * lower) / (2 * reach)
    bend = origin + along * line + np.sqrt(max(0, upper * upper - along * along)) * pole
    R = parallel(unit(knee - origin), unit(bend - origin)).as_matrix()
    S = parallel(unit(ankle - knee), unit(end - bend)).as_matrix()
    return R, S, end - ankle


def plant(a, tr, changes, track):
    """Damp the supporting foot slide without moving the hands or spine."""
    W = world_matrices(a, {**tr, **changes})[:-1]
    h = a.names["Hips"]
    for side in ("Left", "Right"):
        u, v, t, toe = [a.names[side + j] for j in ("UpLeg", "Leg", "Foot", "ToeBase")]
        ankle = W[:, t, :3, 3]
        p = W[:, toe, :3, 3]
        offset = gaussian_filter1d(p, 1.8, axis=0, mode="nearest") - p
        offset[:, 1] = np.maximum(0, -p[:, 1] - 0.015)
        for k, m in enumerate(W):
            if k in (0, len(W) - 1):
                continue
            R, S, shift = brace(
                m[u, :3, 3], m[v, :3, 3], ankle[k], ankle[k] + offset[k]
            )
            U = R @ m[u, :3, :3]
            V = S @ m[v, :3, :3]
            for joint, x, y in [
                ("UpLeg", m[h, :3, :3], U),
                ("Leg", U, V),
                ("Foot", V, m[t, :3, :3]),
            ]:
                track((side + joint, "rotation"))[k] = Rotation.from_matrix(
                    np.linalg.solve(x, y)
                ).as_quat()
            local = np.linalg.solve(m[h, :3, :3], shift)
            for i, phase in enumerate([1.0, 0.86, 0.52, 0.24, 0.08]):
                track((f"Gown{side}{i}", "translation"))[k] += phase * local


def support(a, label, tr, changes, track):
    """Keep the gown and the legs on one stance through an upper-body turn."""
    full = {k: v.copy() for k, v in {**tr, **changes}.items()}
    old = world_matrices(a, full)
    seq = (2, 8, 9, 12) if label == EXECUTE else (6, 9)
    for k in range(seq[0], seq[-1]):
        start = max(j for j in seq if j <= k)
        finish = min(j for j in seq if j > k)
        # During the last phase of standing, keep the restored stance.
        if label == RISE:
            start = finish
        weight = (k - start) / (finish - start) if start != finish else 0
        for key, data in full.items():
            n, t = key
            if not (
                n == "Hips"
                or n.startswith(("Gown", "Boot"))
                or n.endswith(("Leg", "Foot", "ToeBase"))
            ):
                continue
            if key == ("Hips", "translation"):
                lo, hi = max(k - 1, seq[0]), min(k + 1, seq[-1])
                p = data
                smooth = 0.25 * p[lo] + 0.50 * p[k] + 0.25 * p[hi]
                track(key)[k, [0, 2]] = smooth[[0, 2]]
            elif t == "rotation":
                q = Rotation.from_quat(data[start])
                delta = (q.inv() * Rotation.from_quat(data[finish])).as_rotvec()
                track(key)[k] = (q * Rotation.from_rotvec(delta * weight)).as_quat()
            else:
                track(key)[k] = (1.0 - weight) * data[start] + weight * data[finish]
    # Counter-rotate the chest to retain the selected arm orientation.
    m = world_matrices(a, {**tr, **changes})
    H = a.names["Hips"]
    S = a.names["Spine02"]
    ids = np.arange(seq[0], seq[-1])
    local = np.linalg.solve(m[ids, H, :3, :3], old[ids, S, :3, :3])
    track(("Spine02", "rotation"))[ids] = Rotation.from_matrix(local).as_quat()
    d = m[ids, S, :3, 3] - old[ids, S, :3, 3]
    for part in ("Sword", "Bow", "Top string", "Bottom string"):
        key = (part, "translation")
        if key in tr:
            track(key)[ids] += d


def apply(a, label, tr, write, donors, clear_bow=False):
    changes = {}

    def track(key):
        if key not in changes:
            changes[key] = tr[key].copy()
        return changes[key]

    for k, pose in donors.get(label, {}).items():
        for key in sorted(pose.keys() & tr.keys()):
            track(key)[k] = pose[key]
    if label == RISE:
        # The draw holds a smaller bow. Transfer its orientation and position,
        # preserving the full-size bow and both of its tip attachments.
        for k in MATCHES[RISE]:
            center = track(("Bow", "translation"))[k]
            axis = Rotation.from_quat(track(("Bow", "rotation"))[k])
            scale = tr["Bow", "scale"][k]
            track(("Bow", "scale"))[k] = scale
            for part, sign in (("Top string", 1), ("Bottom string", -1)):
                track((part, "scale"))[k] = tr[part, "scale"][k]
                track((part, "translation"))[k] = center + axis.apply(
                    scale * [0, sign * BOW_LIMB, BOW_BRACE]
                )
        wrist = a.names["LeftHand"]
        old = world_matrices(a, tr)[:, wrist, :3, 3]
        new = world_matrices(a, {**tr, **changes})[:, wrist, :3, 3]
        for k in STANCE[RISE]:
            for n in ("Bow", "Top string", "Bottom string"):
                track((n, "translation"))[k] += new[k] - old[k]
    # Keep hold of the bow during the final falling key. Its matching resting
    # image has a different wrist offset because that animation lets go.
    if label == "FallingBackBow":
        w = world_matrices(a, {**tr, **changes})[6]
        wrist = w[a.names["LeftHand"], :3, 3]
        fore = wrist - w[a.names["LeftForeArm"], :3, 3]
        grip = wrist + 0.065 * fore / np.linalg.norm(fore)
        for n in ("Bow", "Top string", "Bottom string"):
            track((n, "translation"))[6] += grip - w[a.names["Bow"], :3, 3]
    if label in SHIFTS:
        frame = a.transforms()[a.names["Armature"], :3, :3]
        for k, delta in SHIFTS[label].items():
            shift = np.asarray(delta) / PIXELS_PER_METRE
            track(("Hips", "translation"))[k] += np.linalg.solve(frame, shift)
            for n in ("Sword", "Bow", "Top string", "Bottom string", "ExtractionArrow"):
                key = (n, "translation")
                if key in tr:
                    track(key)[k] += shift
    if label in (EXECUTE, RISE):
        support(a, label, tr, changes, track)
    if label == EXECUTE:
        plant(a, tr, changes, track)
    if clear_bow and label in ROLL:
        turn_bow(label, {**tr, **changes}, track)
    for key in sorted(changes):
        if np.array_equal(changes[key], tr[key]):
            continue
        tr[key] = changes[key]
        write(*key, tr[key])
