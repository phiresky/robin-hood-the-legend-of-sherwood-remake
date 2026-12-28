"""Insert in-between grip and bowstring corrections in a standalone playback GLB.

Use the native GLB for sprite rendering. The denser tracks preserve the original
key times and transforms, while adding samples between them for glTF viewers.
"""

import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import align, unit
from batches import height, reference_height
from carryfit import subset
from crossbow_recovery import _world
from hand_intersections import count, regions
from passenger_gear import reach_arm
from repair_cast import append_track, save, tracks_for


def sample_tracks(a, c, tr, steps):
    result = {}
    for channel in c.channels:
        key = (a.nodes[channel.target.node].name, channel.target.path)
        v = tr[key]
        kind = c.samplers[channel.sampler].interpolation
        p = np.arange(steps) / steps
        if kind == "STEP":
            values = np.repeat(v[:-1], steps, axis=0)
        elif kind == "LINEAR" and key[1] == "rotation":
            q = Rotation.from_quat(v)
            rot = (q[:-1].inv() * q[1:]).as_rotvec()
            delta = Rotation.from_rotvec(
                (rot[:, None] * p[None, :, None]).reshape(-1, 3)
            )
            values = (
                Rotation.from_quat(np.repeat(v[:-1], steps, axis=0)) * delta
            ).as_quat()
        elif kind == "LINEAR":
            values = (
                v[:-1, None] + np.diff(v, axis=0)[:, None] * p[None, :, None]
            ).reshape(-1, 3)
        else:
            raise ValueError(kind)
        result[key] = np.vstack([values, v[-1]])
    return result


def inspect(src, steps):
    a, _ = subset(src, ("",))
    if a.a.asset.extras and "playbackSubdivisions" in a.a.asset.extras:
        raise ValueError("Use the native sprite bank as input")
    region = regions(a)
    px = height("Crossbowman00") / reference_height(a.a.asset.extras, np.ptp(a.v[:, 1]))
    strings = []
    clashes = []
    drift = []
    for c in a.a.animations:
        tr = sample_tracks(a, c, tracks_for(a, c), steps)
        n = len(c.extras["frames"])
        gap = []
        if ("Crossbow", "rotation") in tr:
            axis = Rotation.from_quat(tr["Crossbow", "rotation"])
            for part in ("Left crossbow string", "Right crossbow string"):
                if (part, "scale") not in tr:
                    continue
                positions = (
                    axis.inv().apply(
                        tr[part, "translation"] - tr["Crossbow", "translation"]
                    )
                    * px
                )
                enabled = tr[part, "scale"][::steps].any(1)
                delta = np.linalg.norm(
                    positions[steps // 2 :: steps]
                    - (positions[::steps][:-1] + positions[::steps][1:]) * 0.5,
                    axis=1,
                )
                for k in np.flatnonzero(enabled[1:] & enabled[:-1] & (delta > 0.3)):
                    strings.append((c.name, int(k), float(delta[k])))
        for i in range(n * steps + 1):
            w = _world(a, tr, i)
            if i % steps:
                hit = count(a, w, px, region)
                if hit:
                    clashes.append([hit, c.name, i / steps])
            if ("Crossbow", "scale") not in tr or not tr["Crossbow", "scale"][i].any():
                gap.append([np.inf, np.inf])
                continue
            gap.append(distance(grasp(a, w, tr, i, px)))
        gap = np.array(gap)
        for k in range(n):
            for j in range(2):
                segment = gap[k * steps : (k + 1) * steps + 1, j]
                if max(segment[0], segment[-1]) <= 2 and segment.max() > 2:
                    drift.append([float(segment.max()), c.name, k, j])
    return sorted(clashes, reverse=True), sorted(drift, reverse=True), strings


def axes(tr, k):
    return Rotation.from_quat(tr["Crossbow", "rotation"][k]).as_matrix()


def grasp(a, w, tr, i, px):
    g = w[[a.names[s + "Grasp"] for s in ("Right", "Left")], :3, 3]
    o = tr["Crossbow", "translation"][i]
    return (g - o) @ axes(tr, i) * px


def distance(p):
    return np.sqrt((p[:, :2] ** 2).sum(1) + np.maximum(abs(p[:, 2]) - 7.0, 0) ** 2)


def correct(a, tr, i, px, bind, size, w, side, delta):
    h = a.names[side + "Hand"]
    f = a.names[side + "ForeArm"]
    target = w[h, :3, 3] + delta / px
    now = w
    for _ in range(2):
        reach_arm(
            a,
            tr,
            i,
            now,
            bind,
            size,
            side,
            target + unit(target - now[f, :3, 3]) * 0.032 * size,
        )
        now = _world(a, tr, i)
    tr[side + "Hand", "rotation"][i] = Rotation.from_matrix(
        now[f, :3, :3].T @ w[h, :3, :3]
    ).as_quat()


def adjust(a, tr, i, n, px, bind, collision, name):
    start = i - i % n
    end = start + n
    f = (i - start) / n
    size = height("Crossbowman00") / px
    w = _world(a, tr, i)
    if ("Crossbow", "translation") not in tr:
        return
    g0 = grasp(a, _world(a, tr, start), tr, start, px)
    g1 = grasp(a, _world(a, tr, end), tr, end, px)
    held = (distance(g0) <= 2) & (distance(g1) <= 2)
    if not tr["Crossbow", "scale"][[start, end]].all():
        return
    p = grasp(a, w, tr, i, px)
    axis = axes(tr, i)
    target = (1 - f) * g0 + f * g1
    # Carry the stock with the interpolated hands. Retain the original
    # barrel roll and interpolate child transforms in local coordinates.
    R = np.eye(3)
    if held.all() and np.linalg.norm(np.diff(p, axis=0)) > 3:
        R = align(unit(target[1] - target[0]), unit(p[1] - p[0]))
    if held.any():
        correction = (p - target @ R.T)[held].mean(0)
        tr["Crossbow", "translation"][i] += axis @ correction / px
        tr["Crossbow", "rotation"][i] = (
            Rotation.from_matrix(axis @ R @ axis.T)
            * Rotation.from_quat(tr["Crossbow", "rotation"][i])
        ).as_quat()
    for part in ("Crossbow bolt", "Left crossbow string", "Right crossbow string"):
        if (part, "translation") not in tr:
            continue
        row = np.array([start, end])
        if not tr[part, "scale"][row].all():
            continue
        at = Rotation.from_quat(tr["Crossbow", "rotation"][row])
        carrier = Rotation.from_quat(tr["Crossbow", "rotation"][i])
        offset = at.inv().apply(
            tr[part, "translation"][row] - tr["Crossbow", "translation"][row]
        )
        local = at.inv() * Rotation.from_quat(tr[part, "rotation"][row])
        delta = (local[0].inv() * local[1]).as_rotvec()
        tr[part, "rotation"][i] = (
            carrier * local[0] * Rotation.from_rotvec(f * delta)
        ).as_quat()
        tr[part, "translation"][i] = tr["Crossbow", "translation"][i] + carrier.apply(
            (1 - f) * offset[0] + f * offset[1]
        )
    if collision:
        local = axes(tr, i)
        envelope = (4 * f * (1 - f)) ** 0.78
        if name.startswith(("StrikingLeft", "StrikingLowLeft")):
            envelope *= 1 + 1.25 * (1 - f) ** 4
        for j, s in enumerate(("Right", "Left")):
            if held.all():
                delta = local[:, 2] * (-1 if j == 0 else 1) * 1.25
            elif not held[j]:
                delta = np.array([-1 if j == 0 else 1, 0.0, 0.0]) * (
                    5.0 if held.any() else 3.5
                )
                # The free glove passes behind the trigger hand as the
                # crossbow turns upright. A lateral arc alone clips it.
                if j == 1 and name in (
                    "TransitionWaitingUprightSpecial",
                    "TransitionSpecialWaitingUpright",
                ):
                    delta[2] = -2.5
            else:
                continue
            correct(a, tr, i, px, bind, size, w, s, delta * envelope)


def write_samples(a, d, binary, c, doc, dense, idx, steps):
    """Preserve each native pose exactly while inserting intermediate samples."""
    n = len(c.extras["frames"])
    tr = tracks_for(a, c)
    old = a.get(c.samplers[0].input).ravel()
    if len(old) != n + 1 or not all(
        np.array_equal(a.get(channel.input).ravel(), old) for channel in c.samplers
    ):
        raise ValueError(f"{c.name}: expected one common clock at native key times")
    times = np.interp(idx / steps, np.arange(n + 1), old).astype("<f4")
    acc = len(d["accessors"])
    d["accessors"].append(
        {
            "bufferView": len(d["bufferViews"]),
            "componentType": 5126,
            "count": len(times),
            "type": "SCALAR",
            "min": [float(times[0])],
            "max": [float(times[-1])],
        }
    )
    d["bufferViews"].append(
        {"buffer": 0, "byteOffset": len(binary), "byteLength": times.nbytes}
    )
    binary.extend(times.tobytes())
    for channel in doc["channels"]:
        node = channel["target"]["node"]
        kind = channel["target"]["path"]
        key = a.nodes[node].name, kind
        doc["samplers"][channel["sampler"]]["input"] = acc
        dense[key][::steps] = tr[key]
        append_track(d, binary, doc, (node, kind), dense[key][idx].astype("<f4"))


def export(src, dst, steps, report):
    a, d = subset(src, ("",))
    binary = bytearray(a.data)
    bind = a.transforms()
    px = height("Crossbowman00") / reference_height(a.a.asset.extras, np.ptp(a.v[:, 1]))
    hits, gaps, strings = report
    collisions = {(name, int(k)) for _, name, k in hits}
    selected = defaultdict(set)
    for _, name, k, *_ in hits + gaps:
        selected[name].add(int(k))
    for name, k, error in strings:
        selected[name].add(k)
    for c, doc in zip(a.a.animations, d["animations"], strict=True):
        if c.name not in selected:
            continue
        tr = tracks_for(a, c)
        dense = sample_tracks(a, c, tr, steps)
        n = len(c.extras["frames"])
        idx = np.array(
            [
                i
                for i in range(n * steps + 1)
                if i % steps == 0 or i // steps in selected[c.name]
            ]
        )
        for i in idx:
            if i % steps:
                adjust(
                    a,
                    dense,
                    i,
                    steps,
                    px,
                    bind,
                    (c.name, i // steps) in collisions,
                    c.name,
                )
        write_samples(a, d, binary, c, doc, dense, idx, steps)
    d["asset"].setdefault("extras", {})["playbackSubdivisions"] = steps
    save(dst, d, binary)


def run(src, dst, steps):
    if (
        src.resolve() == dst.resolve()
        or not src.stem.startswith("Crossbowman")
        or steps < 2
    ):
        raise ValueError(
            "Use a native crossbowman bank, separate output file and at least two subdivisions"
        )
    # Brief crossings during a release can fall between sixteenth steps.
    report = inspect(src, 32)
    print(
        "Subframe intersections, grip losses and string errors:",
        *[len(x) for x in report],
        flush=True,
    )
    export(src, dst, steps, report)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--steps", type=int, default=12)
    args = p.parse_args()
    run(args.src, args.out, args.steps)
