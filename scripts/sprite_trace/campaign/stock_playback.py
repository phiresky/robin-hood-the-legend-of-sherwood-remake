"""Insert in-between grip and bowstring corrections in a standalone playback GLB.

Use the native GLB for sprite rendering. The denser tracks preserve the original
key times and transforms, while adding samples between them for glTF viewers.
"""

import argparse
import itertools
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import align, unit
from batches import height, reference_height
from carryfit import subset
from crossbow_recovery import _world
from hand_intersections import HandSurfaces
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


def sampled_distances(b, w, tr, axis, px):
    pos = tr["Crossbow", "translation"]
    hand = w[:, :, :3, 3][:, [b.names[s + "Grasp"] for s in ("Right", "Left")]]
    local = (hand - pos[:, None]) @ axis * px
    gap = distance(local.reshape(-1, 3)).reshape(-1, 2)
    gap[~tr["Crossbow", "scale"].any(1)] = np.inf
    return gap


def inspect(src, steps):
    a, _ = subset(src, ("",))
    if a.a.asset.extras and "playbackSubdivisions" in a.a.asset.extras:
        raise ValueError("Use the native sprite bank as input")
    hands = HandSurfaces(a)
    px = height("Crossbowman00") / reference_height(a.a.asset.extras, np.ptp(a.v[:, 1]))
    strings = []
    clashes = []
    drift = []
    for c in a.a.animations:
        tr = sample_tracks(a, c, tracks_for(a, c), steps)
        n = len(c.extras["frames"])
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
        w = world_matrices(a, tr)
        for i, hit in hands.intersections(w, px):
            if i % steps:
                clashes.append([hit, c.name, i / steps])
        if ("Crossbow", "rotation") in tr:
            gap = sampled_distances(a, w, tr, axis.as_matrix(), px)
            for k, side, maximum in grip_gaps(gap, np.arange(n + 1) * steps):
                if maximum > 2:
                    drift.append([maximum, c.name, k, side])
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


def transfer(a, tr, i, px, w, f, g0, g1):
    from stock_swing import grip

    # Slide the right palm toward the butt as the free hand closes.
    # Allow a brief two-handed hold before the right hand swings clear.
    def ease(t):
        t = np.clip(t, 0.0, 1.0)
        return t * t * (3 - 2 * t)

    pos = tr["Crossbow", "translation"][i] * px
    forward = axes(tr, i)[:, 2]
    targets = w[[a.names[s + "Grasp"] for s in ("Right", "Left")], :3, 3] * px
    offsets = np.array([g0[0, 2] + (-6 - g0[0, 2]) * ease(f * 1.6), g1[1, 2]])
    close = pos + offsets[:, None] * forward
    weights = np.array([1 - ease((f - 0.7) / 0.3), ease(f / 0.6)])
    grip(a, tr, i, px, palms=targets + (close - targets) * weights[:, None])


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
    # During the right strike the interpolated palms briefly cross.
    # Following their axis here can spin the stock almost a full turn.
    crossing = (
        collision
        and held.all()
        and name == "StrikingRightSmalltalk"
        and start in (0, 2 * n)
    )
    if (
        name in ("BeingStrangled", "Placeholder155")
        and start == 9 * n
        and distance(g0)[0] <= 2
        and distance(g1)[1] <= 2
        and not held.any()
    ):
        transfer(a, tr, i, px, w, f, g0, g1)
    elif crossing:
        from stock_swing import grip

        spread = 4 * f * (1 - f)
        grip(a, tr, i, px, target[:, 2] + np.array([-spread, spread]), (0.018, 0.39))
    elif held.any():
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
    if collision and not crossing:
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


def bottle_contact(a, w, hand):
    pos = w[:, a.names[hand], :3, 3]
    if hand == "RightHand":
        # The archer's grip is measured along the forearm past the wrist.
        direction = pos - w[:, a.names["RightForeArm"], :3, 3]
        pos = pos + 0.05 * direction / np.linalg.norm(direction, axis=1, keepdims=True)
    return pos


def follow_bottle(a, dense, hand):
    # Follow the corrected palm through the arc to the mouth.
    on = dense["Ale bottle", "scale"].any(1)
    palm = bottle_contact(a, world_matrices(a, dense), hand)
    dense["Ale bottle", "translation"][on] = palm[on]


def check_bottle(b, c, idx, tr, w, samples, px, hand):
    on = tr["Ale bottle", "scale"].any(1)
    pickup = idx[c.extras["actionDone"]] * samples
    if on[:pickup].any() or not on[pickup:].all():
        raise ValueError("Bottle visibility changed outside the pickup event")
    delta = tr["Ale bottle", "translation"] - bottle_contact(b, w, hand)
    if np.linalg.norm(delta[on], axis=1).max() * px > 0.3:
        raise ValueError("Bottle left the palm")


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
    for c in a.a.animations:
        if (
            c.name in ("BeingStrangled", "Placeholder155")
            and len(c.extras["frames"]) == 12
        ):
            selected[c.name].add(9)
    if "Ale bottle" in a.names:
        drink = next(c for c in a.a.animations if c.name == "DrinkingAle")
        selected[drink.name].update(
            range(drink.extras["actionDone"], len(drink.extras["frames"]))
        )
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
        if ("Ale bottle", "translation") in dense:
            follow_bottle(a, dense, "RightGrasp")
        write_samples(a, d, binary, c, doc, dense, idx, steps)
    d["asset"].setdefault("extras", {})["playbackSubdivisions"] = steps
    save(dst, d, binary)


def world_matrices(a, tr):
    count = len(next(iter(tr.values())))
    world = np.empty((count, len(a.nodes), 4, 4))

    def visit(i, parent):
        node = a.nodes[i]
        m = np.tile(np.eye(4), (count, 1, 1))
        m[:, :3, 3] = tr.get((node.name, "translation"), node.translation or [0] * 3)
        m[:, :3, :3] = (
            Rotation.from_quat(
                tr.get((node.name, "rotation"), node.rotation or [0, 0, 0, 1])
            ).as_matrix()
            * np.asarray(tr.get((node.name, "scale"), node.scale or [1] * 3))[
                ..., None, :
            ]
        )
        world[:, i] = parent @ m
        for child in node.children:
            visit(child, world[:, i])

    for i in a.a.scenes[0].nodes:
        visit(i, np.eye(4))
    return world


def checked_samples(a, b, px, samples):
    """Check all native keys and hand collisions before measuring weapon contact."""
    if samples < 1:
        raise ValueError(samples)
    hands = HandSurfaces(b)
    for c, other in zip(a.a.animations, b.a.animations, strict=True):
        if c.name != other.name or c.extras != other.extras:
            raise ValueError(c.name)
        orig = tracks_for(a, c)
        new = tracks_for(b, other)
        times = a.get(c.samplers[0].input).ravel()
        dense = b.get(other.samplers[0].input).ravel()
        idx = np.searchsorted(dense, times)
        if (
            np.any(idx >= len(dense))
            or not np.array_equal(dense[idx], times)
            or orig.keys() != new.keys()
        ):
            raise ValueError(c.name)
        for key in orig:
            if not np.array_equal(orig[key], new[key][idx]):
                raise ValueError((c.name, key))
        tr = sample_tracks(b, other, new, samples)
        w = world_matrices(b, tr)
        for k, n in hands.intersections(w, px):
            raise ValueError(
                f"{c.name} at sample {k} has {n} intersecting hand triangle pairs"
            )
        yield c, orig, idx, tr, w


def grip_gaps(gap, idx):
    """Only require continuous contact when both bounding poses hold the stock."""
    for k, (lo, hi) in enumerate(itertools.pairwise(idx)):
        for side in range(2):
            if max(gap[lo, side], gap[hi, side]) <= 2:
                yield k, side, float(gap[lo : hi + 1, side].max())


def excess_turn(axis, idx):
    """Extra radians traveled between native keys beyond the shortest arc."""
    r = Rotation.from_matrix(axis)
    travel = np.r_[0.0, np.cumsum((r[:-1].inv() * r[1:]).magnitude())]
    knots = r[idx]
    return np.diff(travel[idx]) - (knots[:-1].inv() * knots[1:]).magnitude()


def check(src, dst, samples=8):
    a, _ = subset(src, ("",))
    b, _ = subset(dst, ("",))
    px = height("Crossbowman00") / reference_height(a.a.asset.extras, np.ptp(a.v[:, 1]))
    report = []
    for c, orig, idx, tr, w in checked_samples(a, b, px, samples):
        if c.name == "DrinkingAle" and "Ale bottle" in b.names:
            check_bottle(b, c, idx, tr, w, samples, px, "RightGrasp")
        if ("Crossbow", "rotation") not in tr:
            continue
        axis = Rotation.from_quat(tr["Crossbow", "rotation"]).as_matrix()
        pos = tr["Crossbow", "translation"]
        gap = sampled_distances(b, w, tr, axis, px)
        if c.name in ("BeingStrangled", "Placeholder155") and len(idx) == 13:
            transfer_gap = gap[idx[9] * samples : idx[10] * samples + 1]
            if transfer_gap.min(1).max() > 2:
                raise ValueError(
                    f"{c.name}: no palm holding the crossbow during the catch"
                )
        active = tr["Crossbow", "scale"][::samples].any(1)
        if active.all():
            turns = excess_turn(axis, idx * samples)
            if np.any(turns > np.pi / 2):
                raise ValueError(
                    (c.name, int(np.argmax(turns)), "excess crossbow rotation")
                )
        for k, side, d in grip_gaps(gap, idx * samples):
            report.append((d, c.name, k, side))
        # Measure drift from the string center in stock coordinates,
        # allowing for the draw changing between neighboring exported keys.
        for part in ("Left crossbow string", "Right crossbow string"):
            if (part, "scale") not in tr:
                continue
            local = ((tr[part, "translation"] - pos)[:, None] @ axis)[:, 0] * px
            on = tr[part, "scale"][::samples].any(1)
            knots = local[::samples]
            t = np.arange(samples) / samples
            expected = (
                knots[:-1, None] + np.diff(knots, axis=0)[:, None] * t[None, :, None]
            )
            error = np.linalg.norm(
                local[:-1].reshape(-1, samples, 3) - expected, axis=2
            )
            if np.any(error[on[:-1] & on[1:]] > 0.3):
                raise ValueError((c.name, part, "string drift"))
    if not report or max(report)[0] > 2:
        raise ValueError(sorted(report, reverse=True)[:5])
    return report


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
    dst.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dst.parent) as temp:
        trial = Path(temp) / dst.name
        export(src, trial, steps, report)
        grips = check(src, trial)
        print(f"{len(grips)} grips, maximum sampled gap {max(grips)[0]:.3f}px")
        trial.replace(dst)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--steps", type=int, default=12)
    args = p.parse_args()
    run(args.src, args.out, args.steps)
