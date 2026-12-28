"""Rebuild Guard A's asymmetric halberd in its animated shaft coordinates."""

import argparse
import itertools
from pathlib import Path

import numpy as np

from batches import height, reference_height
from carryfit import subset
from hood_fit import prop_primitive
from repair_cast import save


def prop_scale(actor, bank):
    measured = np.ptp(actor.skin(actor.transforms())[:, 1])
    return height(bank) / reference_height(actor.a.asset.extras, measured)


def halberd(px):
    # Measurements in native pixels before the animated scale. The broad
    # edge faces local -X. The raised collar sits below the blade socket.
    v, n, col, tri = [], [], [], []
    metal = np.array([0.40, 0.36, 0.25])
    edge = np.array([0.575, 0.535, 0.41])
    dark = np.array([0.12, 0.10, 0.08])
    wood = np.array([0.38, 0.255, 0.125])

    def face(points, colors):
        a, b, c = np.array(points)[:3]
        normal = np.cross(b - a, c - a)
        normal /= np.linalg.norm(normal)
        i = len(v)
        v.extend(points)
        n.extend([normal] * len(points))
        col.extend(colors)
        for j in range(1, len(points) - 1):
            tri.append([i, i + j, i + j + 1])

    def lathe(rows, count=16):
        for i in range(count):
            angle = 2 * np.pi * np.array([i, i + 1]) / count
            for (p, r, c), (q, s, d) in itertools.pairwise(rows):

                def ring(y, w, angle=angle):
                    return [(w * np.cos(t), y, w * np.sin(t)) for t in angle]

                x, y = ring(p, r)
                z, w = ring(q, s)
                grain = 1 + 0.09 * np.cos(5 * angle[0]) if c is wood else 1
                face([x, z, w, y], [c * grain, d * grain, d * grain, c * grain])
            for row, reverse in [(rows[0], False), (rows[-1], True)]:
                height, radius, color = row
                pair = ring(height, radius)
                face([(0, height, 0), *(pair[::-1] if reverse else pair)], [color] * 3)

    lathe(
        [
            (-41, 0.55, dark),
            (-40.8, 0.78, dark),
            (-39, 0.78, metal),
            (-38.9, 0.68, wood),
            (18, 0.72, wood),
            (20, 0.72, dark),
            (20.5, 1.1, metal),
            (20.9, 1.15, dark),
            (21.5, 2.7, metal),
            (22.5, 2.8, edge),
            (22.9, 1.15, metal),
            (23.1, 1, dark),
            (23.5, 0.75, wood),
            (34, 0.75, dark),
            (34.5, 1.1, metal),
            (41.5, 1.1, metal),
            (42, 0.81, dark),
            (48, 0.55, dark),
            (53, 0.06, metal),
        ]
    )

    def blade(rows):
        for (x, a, b, h, c), (y, d, e, l, f) in itertools.pairwise(rows):
            p = np.array([[x, a, -h], [x, b, -h], [x, b, h], [x, a, h]])
            q = np.array([[y, d, -l], [y, e, -l], [y, e, l], [y, d, l]])
            if x == rows[0][0]:
                face(p[::-1], [c] * 4)
            if y == rows[-1][0]:
                face(q, [f] * 4)
            for i in range(4):
                j = (i + 1) % 4
                face([p[i], p[j], q[j], q[i]], [c, c, f, f])

    blade(
        [
            (-6.9, 33, 43, 0.035, edge),
            (-6.1, 33.6, 42.4, 0.33, edge),
            (-4.9, 34.4, 41.6, 0.47, metal),
            (-1.5, 36.4, 39.6, 0.74, metal),
            (0, 36.4, 39.6, 0.82, dark),
        ]
    )
    blade(
        [
            (0, 36.6, 39.4, 0.78, dark),
            (2.6, 36.6, 39.4, 0.78, metal),
            (3, 36.8, 39.2, 0.7, edge),
        ]
    )
    # Calibrated against visible weapon pixels. The long wooden grip is
    # lighter than the short section above the collar and the steel blade.
    y = np.array(v)[:, 1]
    gain = np.select(
        [y > 43, y > 34, y > 23.1, y > 20, y > -39],
        [0.70, 0.65, 0.56, 0.70, 1.30],
        1.0,
    )
    colors = np.clip(np.array(col) * gain[:, None] ** 2.2, 0, 1)
    return np.array(v) / px, np.array(n), colors, np.array(tri)


def replace_pole(src, dst):
    if src.stem.rstrip("0123456789") != "Guard A" or src.resolve() == dst.resolve():
        raise ValueError("Supply a Guard A GLB and a separate output")
    a, doc = subset(src, ("",))
    binary = bytearray(a.data)
    idx = doc["nodes"][a.names["Pole"]]["mesh"]
    old = doc["meshes"][idx]["primitives"][0]
    prop = prop_primitive(doc, binary, halberd(prop_scale(a, src.stem)))
    prop["material"] = old["material"]
    doc["meshes"][idx]["primitives"] = [prop]
    save(dst, doc, binary)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    replace_pole(args.src, args.out / args.src.name)
