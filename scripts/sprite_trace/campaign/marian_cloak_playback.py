"""Keep Marian's weapons in contact during interpolated GLB playback.

Run after marian_cloak_grip. Retain the native bank for sprite rendering.
Original keys and frame durations remain bit-exact. Sample midpoints
recursively where straight-line motion would detach a grip or bowstring.
"""

import argparse
from pathlib import Path

import numpy as np
from cast_export import game_keys
from marian_cloak_grip import (
    ARROW_HALF,
    ARROW_REST,
    SHAFT_OFFSET,
    STRING_LENGTH,
    native,
    publish,
)
from marian_cloak_hands import BOW_BRACE, BOW_LIMB
from marian_cloak_mesh import unit
from repair_cast import append_track
from scipy.spatial.transform import Rotation
from stock_playback import world_matrices

MAX_ERROR = 0.0016
MAX_DEPTH = 8


def middle(x, rotation=False):
    a = x[:-1]
    b = x[1:]
    if rotation:
        b = b * np.where((a * b).sum(1, keepdims=True) < 0, -1.0, 1.0)
        return unit(a + b)
    return (a + b) * 0.5


def apply(r, v):
    return (r @ v[..., None])[..., 0]


def norm(v):
    return np.linalg.norm(v, axis=-1)


def y_axis(q, direction):
    aux = Rotation.from_quat(q).as_matrix()
    y = unit(direction)
    if np.any(norm(direction) < 1.0e-8):
        raise ValueError("A visible segment must have positive length")
    z = np.cross(aux[:, :, 0], y)
    parallel = norm(z) < 1.0e-7
    z[parallel] = np.cross(aux[parallel, :, 2], y[parallel])
    z = unit(z)
    x = unit(np.cross(y, z))
    R = np.stack([x, y, z], axis=2)
    return Rotation.from_matrix(R).as_quat()


def orient(tr, n):
    return Rotation.from_quat(tr[n, "rotation"]).as_matrix()


def endpoint(t, n, y, z=0.0):
    return t[n, "translation"] + apply(orient(t, n), t[n, "scale"] * [0.0, y, z])


def center(world):
    return world[:, :3, 3], unit(world[:, :3, :3].transpose(0, 2, 1)).transpose(0, 2, 1)


def local_midpoint(key, mid, point):
    """Move along the hand's arc by interpolating offsets in its local frame."""
    p, R = center(key)
    q, S = center(mid)
    loc = apply(R.transpose(0, 2, 1), point - p)
    return q + apply(S, middle(loc))


def conditions(tr):
    """Mark events on native intervals before subdividing them.

    A closed knuckle identifies held gear. An open hand beside a dropped
    weapon should never bind to it. A loaded arrow follows the drawing hand
    until the projectile begins its release.
    """
    out = {}
    for prop, side in [("Sword", "Right"), ("Bow", "Left")]:
        if (prop, "scale") not in tr or (side + "Knuckle", "rotation") not in tr:
            continue
        r = tr[side + "Knuckle", "rotation"]
        bound = (np.abs(r[:, 3]) < 0.98) & (norm(tr[prop, "scale"]) > 0.001)
        out[prop] = bound[1:] | bound[:-1]
    if ("Bow", "scale") in tr and ("RightKnuckle", "rotation") in tr:
        held = np.abs(tr["RightKnuckle", "rotation"][:, 3]) < 0.98
        out["loaded"] = held[1:] & held[:-1]
        shown = norm(tr["ExtractionArrow", "scale"]) > 0.001
        out["flight"] = held[:-1] & (~shown[1:])
    return out


def solve(a, tr, mode, active):
    """Compare standard sampler output with constrained poses, in metres."""
    mid = {
        k: (v[:-1].copy() if mode[k] == "STEP" else middle(v, k[1] == "rotation"))
        for k, v in tr.items()
    }
    w = world_matrices(a, tr)
    u = world_matrices(a, mid)
    err = np.zeros(len(u))
    for prop, side, reach in [("Sword", "Right", 0.082), ("Bow", "Left", 0.144)]:
        if prop not in active:
            continue
        both = active[prop]
        if not both.any():
            continue
        k = a.names[side + "Grip"]
        before = w[:, k]
        after = u[:, k]
        pos = local_midpoint(before, after, tr[prop, "translation"])
        _, R = center(before)
        _, S = center(after)
        relative = R.transpose(0, 2, 1) @ orient(tr, prop)
        spin = middle(Rotation.from_matrix(relative).as_quat(), True)
        M = S @ Rotation.from_quat(spin).as_matrix()
        miss = norm(pos - mid[prop, "translation"]) + reach * norm(
            M[:, :, 1] - orient(mid, prop)[:, :, 1]
        )
        err[both] = np.maximum(err[both], miss[both])
        mid[prop, "translation"][both] = pos[both]
        mid[prop, "rotation"][both] = Rotation.from_matrix(M[both]).as_quat()
    if ("Bow", "scale") in tr:
        visible = norm(mid["Bow", "scale"]) > 0.001
        upper = "Top string"
        lower = "Bottom string"
        start = endpoint(tr, upper, STRING_LENGTH)
        base = endpoint(tr, "Bow", 0, BOW_BRACE)
        nock = endpoint(mid, "Bow", 0, BOW_BRACE) + middle(start - base)
        grip = a.names["RightGrip"]
        if "loaded" in active:
            both = active["loaded"]
            aim = local_midpoint(w[:, grip], u[:, grip], start)
            nock[both] = aim[both]
            arrow = "ExtractionArrow"
            # The arrow remains on the string through the release.
            shown = active["loaded"] & (norm(mid[arrow, "scale"]) > 0.001) & visible
            flying = active["flight"] & (norm(mid[arrow, "scale"]) > 0.001) & visible
            if flying.any():
                rest = endpoint(mid, "Bow", 0, BOW_BRACE)
                arrow_end = endpoint(mid, arrow, -ARROW_HALF)
                back = np.sum((rest - arrow_end) * orient(mid, "Bow")[:, :, 2], axis=1)
                t = np.clip(back / 0.075, 0, 1)
                nock[flying] = (
                    rest[flying] + (arrow_end - rest)[flying] * t[flying, None]
                )
            if shown.any():
                up = orient(mid, "Bow")[:, :, 1]
                rest = mid["Bow", "translation"]
                out = unit(np.cross(up, rest - nock))
                axis = unit(rest + ARROW_REST * up - SHAFT_OFFSET * out - nock)
                d = ARROW_HALF * mid[arrow, "scale"][:, 1, None]
                target = nock + d * axis
                miss = np.maximum(
                    norm(endpoint(mid, arrow, -ARROW_HALF) - nock),
                    norm(target - mid[arrow, "translation"]),
                )
                err[shown] = np.maximum(err[shown], miss[shown])
                mid[arrow, "translation"][shown] = target[shown]
                mid[arrow, "rotation"][shown] = y_axis(
                    mid[arrow, "rotation"][shown], axis[shown]
                )
        join = norm(
            endpoint(mid, upper, STRING_LENGTH) - endpoint(mid, lower, STRING_LENGTH)
        )
        err[visible] = np.maximum(err[visible], join[visible])
        for cord, sign in [(upper, 1), (lower, -1)]:
            p = endpoint(mid, "Bow", sign * BOW_LIMB, BOW_BRACE)
            segment = nock - p
            miss = np.maximum(
                norm(p - mid[cord, "translation"]),
                norm(nock - endpoint(mid, cord, STRING_LENGTH)),
            )
            err[visible] = np.maximum(err[visible], miss[visible])
            mid[cord, "translation"][visible] = p[visible]
            mid[cord, "rotation"][visible] = y_axis(
                mid[cord, "rotation"][visible], segment[visible]
            )
            mid[cord, "scale"][visible, 1] = norm(segment[visible]) / STRING_LENGTH
    return mid, err


def insert(old, mid, sel):
    combined = np.empty((2 * len(old) - 1, *old.shape[1:]), dtype=old.dtype)
    combined[::2] = old
    combined[1::2] = mid
    use = np.ones(len(combined), bool)
    use[1::2] = sel
    return combined[use]


# Additional roll at one-quarter, one-half and three-quarters of the
# indicated intervals. These corrections are calibrated on the matched
# native bank with unloaded bow clearance. Never change a source key.
ROLL_PATH = {
    "TransitionEquipBow": {
        2: (-20, -30, -15),
        4: (0, 5, 10),
        5: (-5, -20, -12),
        6: (16, 10, 5),
    },
    "TransitionUnequipBow": {
        1: (-5, -10, -15),
        2: (-12, -20, -8),
        3: (15, 8, 2),
        5: (-15, -22, -20),
    },
    "ExtractingArrowBow": {7: (-8, -16, -7)},
    "StandingUpBow": {3: (20, 16, 10), 5: (0, 5, 10), 6: (35, 25, 10)},
}


def turn_between(label, tr):
    for k, angles in ROLL_PATH[label].items():
        idx = slice(4 * k + 1, 4 * k + 4)
        prev = Rotation.from_quat(tr["Bow", "rotation"][idx])
        turn = (
            prev
            * Rotation.from_rotvec(np.deg2rad(angles)[:, None] * [0, 1, 0])
            * prev.inv()
        )
        center = tr["Bow", "translation"][idx]
        for part in ("Bow", "Top string", "Bottom string"):
            key = (part, "rotation")
            tr[key][idx] = (turn * Rotation.from_quat(tr[key][idx])).as_quat()
            if part != "Bow":
                key = (part, "translation")
                tr[key][idx] = center + turn.apply(tr[key][idx] - center)


def update(a, d, binary, c, clear_bow=False):
    tr = {}
    mode = {}
    for channel in c["channels"]:
        sampler = c["samplers"][channel["sampler"]]
        key = (a.nodes[channel["target"]["node"]].name, channel["target"]["path"])
        tr[key] = a.get(sampler["output"]).copy()
        mode[key] = sampler.get("interpolation", "LINEAR")
    if not any((p, "scale") in tr for p in ["Sword", "Bow"]):
        return 0
    if len({s["input"] for s in c["samplers"]}) != 1 or set(mode.values()) - {
        "LINEAR",
        "STEP",
    }:
        raise ValueError(f"Unexpected animation samples for {c['name']}")
    times = a.get(c["samplers"][0]["input"]).ravel()
    initial = len(times)
    if initial != len(game_keys(c["extras"], times)):
        raise ValueError(f"Expected native keys for {c['name']}")
    gates = conditions(tr)
    if clear_bow and c["name"] in ROLL_PATH:
        for i in range(2):
            mid, _ = solve(a, tr, mode, gates)
            select = np.ones(len(times) - 1, dtype=bool)
            gates = {k: np.repeat(v, 2) for k, v in gates.items()}
            times = insert(times, middle(times), select)
            tr = {k: insert(v, mid[k], select) for k, v in tr.items()}
        turn_between(c["name"], tr)
    for it in range(MAX_DEPTH + 1):
        mid, error = solve(a, tr, mode, gates)
        if not np.isfinite(error).all():
            raise ValueError(f"Non-finite contact error for {c['name']}")
        selected = error > MAX_ERROR
        if not selected.any():
            break
        if it == MAX_DEPTH:
            raise ValueError(f"Contact constraints did not converge for {c['name']}")
        gates = {k: np.repeat(v, 1 + selected.astype(int)) for k, v in gates.items()}
        times = insert(times, middle(times), selected)
        tr = {k: insert(v, mid[k], selected) for k, v in tr.items()}
    if initial == len(times):
        return 0
    game_keys(c["extras"], times)
    index = len(d["accessors"])
    d["accessors"].append(
        {
            "bufferView": len(d["bufferViews"]),
            "componentType": 5126,
            "type": "SCALAR",
            "count": len(times),
            "min": [float(times[0])],
            "max": [float(times[-1])],
        }
    )
    d["bufferViews"].append(
        {"buffer": 0, "byteOffset": len(binary), "byteLength": times.nbytes}
    )
    binary.extend(times.tobytes())
    for sampler in c["samplers"]:
        sampler["input"] = index
    used = set()
    for channel in c["channels"]:
        k = channel["sampler"]
        if k in used:
            continue
        used.add(k)
        node = channel["target"]["node"]
        kind = channel["target"]["path"]
        append_track(
            d, binary, c, (node, kind), tr[a.nodes[node].name, kind].astype("<f4")
        )
    return len(times) - initial


def build(path, output, clear_bow=False):
    a, d = native(path, output, equipped=True)
    binary = bytearray(a.data)
    total = sum(update(a, d, binary, c, clear_bow) for c in d["animations"])
    if total == 0:
        raise ValueError("No motion between grip poses was found")
    d["asset"].setdefault("extras", {})["playbackSubdivisions"] = "adaptive"
    publish(output, d, binary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--clear-bow",
        action="store_true",
        help="Use after marian_cloak_grip --clear-bow to avoid string contact between poses",
    )
    build(**vars(parser.parse_args()))
