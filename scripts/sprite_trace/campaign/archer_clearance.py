"""Separate skinned gloves at native keys and in the archer playback GLB."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from archer_contacts import palm_positions
from archer_grip import check_grip, close_grip
from archer_playback import CLIPS, check, export
from carryfit import subset
from halberd import prop_scale
from hand_intersections import HandSurfaces
from precision_feet import world
from reconstruct_bow import _axes, _put
from repair_cast import refit, save, tracks_for
from stock_playback import (
    check_bottle,
    checked_samples,
    follow_bottle,
    sample_tracks,
    world_matrices,
    write_samples,
)
from stock_swing import grip

# Sample candidate separating planes with both normal directions.
rng = np.random.default_rng(59)
axes = rng.normal(size=(3, 256))
axes /= np.linalg.norm(axes, axis=0)
axes = np.c_[axes, -axes]


def adjust(a, tr, k, px, d):
    w = world(a, tr, k)
    palms = np.array([palm_positions(w, a.names, s) * px for s in ("Right", "Left")])
    weight = 0.5
    if ("ExtractionArrow", "scale") in tr and tr["ExtractionArrow", "scale"][k].any():
        origin = tr["ExtractionArrow", "translation"][k] * px
        weight = float(
            np.linalg.norm(palms[1] - origin) < np.linalg.norm(palms[0] - origin)
        )
    if ("Bow", "scale") in tr and tr["Bow", "scale"][k].any():
        origin = tr["Bow", "translation"][k] * px
        if np.linalg.norm(palms[1] - origin) < 2:
            weight = 1
    target = palms + np.array([-weight, 1 - weight])[:, None] * d
    grip(a, tr, k, px, palms=target, weapon="Bow", wrist_extension=0.05)


def native(bank, c, model, tr, orig):
    h = HandSurfaces(model)
    px = prop_scale(model, bank)
    n = len(c.extras["frames"])
    for _ in range(4):
        hits = list(h.intersections(world_matrices(model, tr)[:n], px))
        if not hits:
            return
        for k, _ in hits:
            w = world(model, tr, k)
            m = (w[h.nodes] @ h.inv)[:, :3]
            points = h.weights @ m.transpose(0, 2, 1).reshape(-1, 3) * px
            l, r = [points[i] for i in h.vertices]
            gap = (l @ axes).min(0) - (r @ axes).max(0)
            d = axes[:, gap.argmax()] * (0.45 - gap.max())
            adjust(model, tr, k, px, d)
    if list(h.intersections(world_matrices(model, tr)[:n], px)):
        raise ValueError(f"{c.name}: glove overlap")


# Choose a continuous detour. Independently taking the nearest plane at
# each instant can swap hands through each other between two clear samples.
def route(a, tr, w, start, steps, px, h):
    directions = axes[:, ::4]
    candidates = []
    for i in range(start + 1, start + steps):
        m = (w[i, h.nodes] @ h.inv)[:, :3]
        points = h.weights @ m.transpose(0, 2, 1).reshape(-1, 3) * px
        l, r = [points[j] for j in h.vertices]
        gap = (l @ directions).min(0) - (r @ directions).max(0)
        candidates.append(directions.T * np.maximum(0.48 - gap, 0)[:, None])
    for j, d in enumerate(detour(candidates)):
        if np.linalg.norm(d) > 0.001:
            adjust(a, tr, start + j + 1, px, d)


def detour(candidates):
    """Minimize total displacement and velocity between fixed end poses."""
    cost = np.zeros(1)
    prev = np.zeros((1, 3))
    links = []
    for pts in candidates + [np.zeros((1, 3))]:
        dist = cost[:, None] + 9 * np.sum((prev[:, None] - pts[None]) ** 2, axis=-1)
        links.append(dist.argmin(0))
        cost = dist.min(0) + (pts**2).sum(1)
        prev = pts
    idx = 0
    route = np.empty((len(candidates), 3))
    for j in range(len(candidates) - 1, -1, -1):
        idx = links[j + 1][idx]
        route[j] = candidates[j][idx]
    return route


def extraction_gap(a, w, px):
    arrow = w[:, a.names["ExtractionArrow"]]
    axis = arrow[:, :3, 1]
    direction = axis / np.linalg.norm(axis, axis=1, keepdims=True).clip(1e-8)
    return (arrow[:, :3, 3] - palm_positions(w, a.names, "Right")) * px - 7 * direction


def fitted_pull(c, a, w, px, keys):
    if c.name not in {
        "ExtractingArrowSword",
        "ExtractingArrowUpright",
        "ExtractingArrowBow",
    }:
        return False
    gap = np.linalg.norm(extraction_gap(a, w[keys], px), axis=1).max()
    if "RightCurl1" in a.names:
        if gap > 0.15:
            raise ValueError(f"{c.name}: missed extraction grip by {gap:.3f}px")
        return True
    return gap < 0.05


def smooth(intermediate, dst):
    a, d = subset(intermediate, ("",))
    h = HandSurfaces(a)
    px = prop_scale(a, "Archer00")
    binary = bytearray(a.data)
    steps = 16

    for c, doc in zip(a.a.animations, d["animations"], strict=True):
        if c.name in CLIPS:
            continue
        n = len(c.extras["frames"])
        tr = tracks_for(a, c)
        dense = sample_tracks(a, c, tr, steps)
        w = world_matrices(a, dense)
        changed = close_grip(a, c, dense, w, px, steps)
        if changed:
            w = world_matrices(a, dense)
        hits = list(h.intersections(w, px))
        intervals = {i // steps for i, _ in hits} | changed
        if ("Bow", "scale") in tr:
            visible = tr["Bow", "scale"].any(1)
            for k in range(n):
                if not (visible[k] and visible[k + 1]):
                    continue
                for sign, node in ((1, "Upper string"), (-1, "Lower string")):
                    s = slice(k * steps, (k + 1) * steps)
                    rot = w[s, a.names["Bow"], :3, :3]
                    tip = dense["Bow", "translation"][s] + 1.78 * (
                        0.356 * sign * rot[:, :, 1] - 0.129 * rot[:, :, 2]
                    )
                    if (
                        np.linalg.norm(
                            tip - dense[node, "translation"][s], axis=1
                        ).max()
                        * px
                        > 0.18
                    ):
                        intervals.add(k)
        if ("Ale bottle", "translation") in tr:
            intervals.update(range(n))
        pull = fitted_pull(c, a, w, px, np.arange(5, 8) * steps)
        if pull:
            intervals.update((5, 6))
        if not intervals:
            continue
        idx = np.array(
            [
                i
                for i in range(n * steps + 1)
                if i % steps == 0 or i // steps in intervals
            ]
        )

        for i in idx:
            if i % steps == 0:
                continue
            k = i // steps
            if ("Bow", "scale") in tr and visible[k] and visible[k + 1]:
                rot = w[i, a.names["Bow"], :3, :3]
                rest = dense["Bow", "translation"][i] - 0.129 * 1.78 * rot[:, 2]
                for node, sign in (("Upper string", 1), ("Lower string", -1)):
                    tip = rest + sign * 0.356 * 1.78 * rot[:, 1]
                    _put(
                        dense,
                        node,
                        i,
                        tip,
                        _axes(rest - tip, rot[:, 0]),
                        [1.75, 0.356, 1.75],
                    )
        for k in sorted({i // steps for i, _ in hits}):
            route(a, dense, w, k * steps, steps, px, h)
        if ("Ale bottle", "translation") in tr:
            follow_bottle(a, dense, "RightHand")
        if pull:
            # Follow the right hand until the shaft is released on the next key.
            sl = np.arange(5 * steps, 7 * steps)
            sl = sl[sl % steps != 0]
            gap = extraction_gap(a, world_matrices(a, dense)[sl], px)
            dense["ExtractionArrow", "translation"][sl] -= gap / px
        write_samples(a, d, binary, c, doc, dense, idx, steps)
    save(dst, d, binary)


def playback(src, dst):
    if src.resolve() == dst.resolve():
        raise ValueError("Use a separate playback file")
    with TemporaryDirectory() as work:
        base = Path(work) / src.name
        export(src, base, 16)
        smooth(base, dst)
    print(check(src, dst))
    a, _ = subset(src, ("",))
    b, _ = subset(dst, ("",))
    px = prop_scale(a, "Archer00")
    count = 0
    grips = []
    for c, orig, idx, dense, w in checked_samples(a, b, px, 8):
        if c.name == "DrinkingAle" and "Ale bottle" in b.names:
            check_bottle(b, c, idx, dense, w, 8, px, "RightHand")
        if fitted_pull(c, b, w, px, idx[5:8] * 8):
            held = w[8 * idx[5] : 8 * idx[7] + 1]
            if np.linalg.norm(extraction_gap(b, held, px), axis=1).max() > 0.3:
                raise ValueError(f"{c.name}: lost contact with arrow")
        if c.name not in CLIPS and ("Bow", "scale") in orig:
            for k, side, gap in check_grip(w, b.names, px, idx, 8):
                grips.append((gap, c.name, k, side))
        count += len(w)
    print(count, "samples checked")
    if not grips or max(grips)[0] > 2.05:
        raise ValueError(f"Sustained grips failed: {sorted(grips,reverse=True)[:5]}")
    print(len(grips), "sustained grips, maximum gap", max(grips))


def pack_playback(src, dst):
    from uniform_review import uniform
    from variant_glb import pack

    name = "Archer00.glb"
    base = dst.parent / name
    if src.resolve() == dst.parent.resolve() or dst.name != "Archer.glb":
        raise ValueError("Use a separate directory and output Archer.glb")
    playback(src / "Archer00" / name, base)
    models = [base]
    for i in range(1, 6):
        bank = f"Archer0{i}"
        path = dst.parent / (bank + ".glb")
        uniform(base, src / bank / path.name, path)
        models.append(path)
    pack(models, dst)
    pack(models, dst, verify=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    p.add_argument("--playback", action="store_true")
    p.add_argument(
        "--pack", action="store_true", help="Use a scored uniform directory as input"
    )
    args = p.parse_args()
    if args.pack:
        pack_playback(args.src, args.dst)
    elif args.playback:
        playback(args.src, args.dst)
    else:
        refit(args.src, args.dst, hook=native)
