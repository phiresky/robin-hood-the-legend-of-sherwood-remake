"""Sample the archer's grip and both halves of the bowstring between sprite keys."""

import argparse
from pathlib import Path

import numpy as np

from archer_contacts import LOAD, SHOT, SOURCES, UNLOAD, contacts
from carryfit import subset
from halberd import prop_scale
from reconstruct_bow import _axes, _put
from repair_cast import save, tracks_for
from stock_playback import sample_tracks, world_matrices, write_samples


def correct(name, tr, w, names, i, steps):
    t = i / steps

    def palm(side):
        wrist = w[names[side + "Hand"], :3, 3]
        delta = wrist - w[names[side + "ForeArm"], :3, 3]
        return wrist + 0.05 * delta / np.linalg.norm(delta)

    pos = palm("Left")
    tr["Bow", "translation"][i] = pos
    rot = w[names["Bow"], :3, :3]
    up, front = rot[:, 1], rot[:, 2]
    rest = pos - 0.129 * 1.78 * front
    nock = rest
    if name.startswith(SHOT):
        if t < 1:
            # Follow the projectile until the cord reaches its rest plane.
            origin = tr["Arrow", "translation"][i]
            # Relax lateral displacement as the shaft clears the rest.
            depth = max(0.0, (rest - origin) @ front)
            lateral = origin - rest + depth * front
            nock = rest - depth * front + min(1.0, depth / 0.1) * lateral
    else:
        draw = palm("Right")
        tr["Arrow", "translation"][i] = draw
        amount = 1.0
        if name == LOAD:
            amount = np.clip(t - 3, 0, 1)
        elif name == UNLOAD:
            amount = max(0, 1 - t)
        nock = rest + (draw - rest) * amount
        if (
            (name == LOAD and t >= 3)
            or (name == UNLOAD and t <= 1)
            or name not in (LOAD, UNLOAD)
        ):
            tr["Arrow", "rotation"][i] = _axes(pos - draw, up)
    for node, sign in (("Upper string", 1), ("Lower string", -1)):
        tip = rest + sign * 0.356 * 1.78 * up
        delta = nock - tip
        _put(
            tr,
            node,
            i,
            tip,
            _axes(delta, rot[:, 0]),
            [1.75, np.linalg.norm(delta) / 1.78, 1.75],
        )


def export(src, dst, steps):
    if src.resolve() == dst.resolve() or steps < 2:
        raise ValueError("Use a separate output and at least two samples")
    a, d = subset(src, tuple(SOURCES))
    binary = bytearray(a.data)
    px = prop_scale(a, "Archer00")
    docs = {c["name"]: c for c in d["animations"]}
    for c in a.a.animations:
        if c.name not in SOURCES:
            continue
        n = len(c.extras["frames"])
        tr = tracks_for(a, c)
        reason = contacts(
            c.name, c.extras["actionDone"], world_matrices(a, tr)[:n], a.names, px
        )
        if reason:
            raise ValueError((c.name, reason))
        if n == 1:
            continue
        dense = sample_tracks(a, c, tr, steps)
        w = world_matrices(a, dense)
        for i in range((n - 1) * steps):
            if i % steps:
                correct(c.name, dense, w[i], a.names, i, steps)
        idx = np.r_[np.arange((n - 1) * steps + 1), n * steps]
        write_samples(a, d, binary, c, docs[c.name], dense, idx, steps)
    d["asset"].setdefault("extras", {})["playbackSubdivisions"] = steps
    save(dst, d, binary)


def check(src, dst, samples=8):
    """Resample the actual exported tracks and compare every native transform."""
    from stock_playback import checked_samples

    a, _ = subset(src, tuple(SOURCES))
    b, _ = subset(dst, tuple(SOURCES))
    px = prop_scale(a, "Archer00")
    maxima = {}

    def measure(label, delta):
        maxima[label] = max(
            maxima.get(label, 0.0),
            float(np.linalg.norm(delta, axis=1).max()) * float(px),
        )

    for c, orig, idx, tr, w in checked_samples(a, b, px, samples):

        def pos(name, w=w):
            return w[:, b.names[name], :3, 3]

        def palm(side):
            v = pos(side + "Hand") - pos(side + "ForeArm")
            return pos(side + "Hand") + 0.05 * v / np.linalg.norm(
                v, axis=1, keepdims=True
            )

        def end(node, w=w):
            return pos(node) + 1.78 * w[:, b.names[node], :3, 1]

        grip = pos("Bow")
        measure("grip", grip - palm("Left"))
        upper = end("Upper string")
        measure("string", upper - end("Lower string"))
        axes = w[:, b.names["Bow"], :3, :3]
        rest = grip - 0.129 * 1.78 * axes[:, :, 2]
        for sign, node in ((1, "Upper string"), (-1, "Lower string")):
            measure("tip", pos(node) - rest - sign * 0.356 * 1.78 * axes[:, :, 1])
        visible = tr["Arrow", "scale"][:, 1] > 0
        if c.name.startswith(SHOT):
            visible[1:] = False
        arrow = pos("Arrow")
        measure("arrow", arrow[visible] - palm("Right")[visible])
        if c.name == LOAD:
            visible[: idx[4] * samples] = False
        elif c.name == UNLOAD:
            visible[1:] = False
        measure("nock", upper[visible] - arrow[visible])
    if not maxima or not all(v < 0.25 for v in maxima.values()):
        raise ValueError(maxima)
    return maxima


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    p.add_argument("--steps", type=int, default=16)
    args = p.parse_args()
    export(args.src, args.dst, args.steps)
    print(check(args.src, args.dst))
