"""Small-scale wood, brass, leather and forged fittings in sprite-pixel units."""

import itertools

import numpy as np
from scipy.spatial.transform import Rotation
from trimesh import Trimesh, creation

from archer_restore_wood import lathe, tube
from guard_restore_ik import turn
from reconstruct_bow import _attribute

OAK = np.array([0.32, 0.145, 0.05])
HIDE = np.array([0.126, 0.049, 0.022])
BRASS = np.array([0.66, 0.35, 0.085])
RUSSET = np.array([0.52, 0.022, 0.012])
IRON = np.array([0.255, 0.29, 0.34])
STEEL = np.array([0.48, 0.53, 0.60])


def place(mesh, offset, rotation=None):
    v, n, c, f = mesh
    if rotation is not None:
        v, n = v @ rotation.T, n @ rotation.T
    return v + offset, n, c, f


def join(parts):
    v, n, c, f = zip(*parts, strict=True)
    offsets = np.cumsum([0] + [len(x) for x in v[:-1]])
    return (
        np.vstack(v),
        np.vstack(n),
        np.vstack(c),
        np.vstack([tri + i for tri, i in zip(f, offsets, strict=True)]),
    )


def flat(v, f, color):
    v = np.asarray(v)[f].reshape(-1, 3)
    f = np.arange(len(v)).reshape(-1, 3)
    n = Trimesh(v, f, process=False).face_normals
    return v, n.repeat(3, 0), np.broadcast_to(color, v.shape).copy(), f


def panel(outline, z0, z1, tint):
    # Convex outline counterclockwise as seen from the painted face.
    xy = np.asarray(outline)
    count = len(xy)
    v = np.vstack((np.c_[xy, np.full(count, z0)], np.c_[xy, np.full(count, z1)]))
    f = []
    for i in range(count):
        j = (i + 1) % count
        f.extend([[i, j, i + count], [j, j + count, i + count]])
    for i in range(1, count - 1):
        f.extend([[0, i + 1, i], [count, count + i, count + i + 1]])
    return flat(v, np.array(f), tint)


def rivet(x, y, z, sign, radius=0.18):
    stud = lathe(
        [
            (-0.06, radius, HIDE),
            (0.01, radius, BRASS * 0.65),
            (0.08, radius * 0.79, BRASS * 1.25),
            (0.115, radius * 0.42, BRASS),
        ],
        8,
    )
    return place(
        stud, [x, y, z], Rotation.from_euler("x", sign * np.pi / 2).as_matrix()
    )


def painted_face():
    """Follow the six edges with a red oak field, darker under the folded lip."""
    x, t = np.meshgrid(np.linspace(-1.0, 1.0, 97), np.linspace(0.0, 1.0, 29))
    low = -12.544 + 8.404 * np.abs(x)
    high = 12.544 - 1.344 * np.abs(x)
    y = (low * (1 - t) + high * t) * 0.95
    x = x * (7.67 + 0.45 * t) * 0.95
    # fine grain below the lacquer and a broad value change along the plank
    # width. Use vertex colors because the sprite renderer reads those too.
    grain = np.sin(x * 11.0 + np.sin(y * 0.5) * 0.4) + np.cos(x * 28.0 + 0.3 * y)
    light = (
        1.03
        + 0.048 * grain
        + 0.044 * np.cos(3 * x + 0.07 * y)
        - 0.22 * (np.abs(2 * t - 1) ** 18 + (x / 7.6) ** 18)
    )
    colors = light.reshape(-1, 1) * RUSSET
    v = np.c_[x.ravel(), y.ravel(), np.full(x.size, 1.48)]
    n = np.zeros_like(v)
    n[:, 2] = 1.0
    a = np.arange(x.size).reshape(x.shape)[:-1, :-1].ravel()
    b = a + x.shape[1]
    return v, n, colors, np.vstack([np.c_[a, a + 1, b], np.c_[b, a + 1, b + 1]])


def shield(crest):
    # Match the existing six corners and preserve the gold relief.
    xy = np.array(
        [
            [0, 12.544],
            [-8.12, 11.2],
            [-7.67, -4.14],
            [0, -12.544],
            [7.67, -4.14],
            [8.12, 11.2],
        ]
    )
    parts = [panel(xy * 0.982, 0.08, 1.35, OAK), painted_face(), crest]
    # Fold brass over the outer edge, with the turned lip facing the paint.
    rings = [
        (0.926, 0.02, 0.56),
        (0.99, -0.01, 0.92),
        (1, 0.1, 0.76),
        (1, 1.4, 0.69),
        (0.987, 1.54, 1.28),
        (0.937, 1.54, 0.96),
        (0.925, 1.46, 0.60),
    ]
    for (r, z, b), (s, h, d) in itertools.pairwise(rings):
        v = np.vstack((np.c_[r * xy, np.full(6, z)], np.c_[s * xy, np.full(6, h)]))
        i = np.arange(6)
        j = (i + 1) % 6
        parts.append(
            flat(
                v,
                np.vstack([np.c_[i, j, 6 + i], np.c_[j, 6 + j, 6 + i]]),
                BRASS * (b + d) / 2,
            )
        )
    # Six backing planks. Cut the ends to the heater outline and leave a
    # narrow gap between boards so the darker substrate shows through.
    for i in range(6):
        x0 = -7.08 + i * 2.36 + 0.027
        x1 = x0 + 2.31

        def bottom(x):
            return -11.88 + 1.092 * abs(x)

        def top(x):
            return 11.84 - 0.164 * abs(x)

        board = [[x0, bottom(x0)], [x1, bottom(x1)], [x1, top(x1)], [x0, top(x0)]]
        parts.append(
            panel(board, -0.045, 0.16, OAK * [0.7, 0.9, 1.0, 0.88, 0.75, 0.93][i])
        )
        for j in range(6):
            x = x0 + 0.15 + j * 0.36
            y0 = bottom(x) + 0.4 + (i + j) % 3 * 0.7
            y1 = top(x) - 0.3 - (i * 3 + j) % 4
            parts.append(
                panel(
                    [[x, y0], [x + 0.038, y0], [x + 0.075, y1], [x + 0.058, y1]],
                    -0.055,
                    -0.035,
                    OAK * 0.53,
                )
            )
    for a, b in zip(xy, np.roll(xy, -1, axis=0), strict=True):
        for t in np.arange(0, 1, 0.25):
            x, y = (a + (b - a) * t) * 0.961
            parts.append(rivet(x, y, 1.54, 1, 0.155))
    for y, width in [(-4.3, 6.65), (4.3, 6.92)]:
        parts.append(
            panel(
                [
                    [-width, y - 0.53],
                    [width, y - 0.53],
                    [width, y + 0.53],
                    [-width, y + 0.53],
                ],
                -0.29,
                -0.04,
                IRON * 0.5,
            )
        )
        for x in [-width + 0.45, -2, 2, width - 0.45]:
            parts.append(rivet(x, y, -0.29, -1, 0.215))
        parts.append(
            panel(
                [
                    [-0.47, y - 0.46],
                    [0.47, y - 0.46],
                    [0.47, y + 0.46],
                    [-0.47, y + 0.46],
                ],
                -2.52,
                -0.2,
                IRON * 0.75,
            )
        )
    parts.append(
        place(
            lathe(
                [
                    (-4.3, 0.49, IRON),
                    (-3.8, 0.57, BRASS),
                    (-3.54, 0.56, HIDE),
                    (3.54, 0.56, HIDE),
                    (3.8, 0.57, BRASS),
                    (4.3, 0.49, IRON),
                ],
                12,
            ),
            [0, 0, -2.2],
        )
    )
    return join(parts)


def handle(hatchet=False):
    radius = 0.49 if hatchet else 0.616
    low, high = (-4.41, 8.036) if hatchet else (-3.248, 12.936)
    rows = [
        (low, 0.88, IRON),
        (low + 0.1, 1.10, STEEL),
        (low + 0.33, 1.10, IRON),
        (low + 0.40, 1.04, BRASS),
        (low + 0.54, 1.0, HIDE),
    ]
    for y in np.linspace(low + 0.6, 2.4, 11):
        rows.extend(
            [
                (y, 0.975, HIDE * 0.67),
                (y + 0.055, 1.026, HIDE * 1.52),
                (y + 0.35, 1.012, HIDE),
            ]
        )
    rows.extend(
        [
            (2.83, 1.0, HIDE),
            (2.90, 1.06, BRASS),
            (3.04, 1.06, BRASS * 0.65),
            (3.09, 0.97, OAK),
        ]
    )
    for y in np.linspace(3.13, high - 1.08, 8):
        rows.append((y, 0.95, OAK * 1.18))
    rows.extend(
        [
            (high - 1, 0.99, IRON * 0.5),
            (high - 0.94, 1.13, STEEL),
            (high - 0.8, 1.13, IRON),
            (high - 0.74, 1.08, BRASS),
            (high - 0.66, 1.08, BRASS * 0.76),
            (high - 0.62, 1.14, IRON),
            (high - 0.18, 1.14, IRON),
            (high - 0.10, 1.14, STEEL),
            (high, 0.92, IRON),
        ]
    )
    heights, radii, colors = zip(*rows, strict=True)
    t = np.arange(20) * np.pi / 10
    r = np.array(radii)[:, None] * radius
    brightness = np.where(
        np.asarray(heights)[:, None] > 3,
        1 + 0.12 * np.cos(7 * t) + 0.06 * np.sin(4 * t),
        1 + 0.035 * np.cos(5 * t),
    )
    return tube(
        r * np.cos(t),
        np.array(heights)[:, None],
        r * np.sin(t),
        brightness[:, :, None] * np.array(colors)[:, None],
    )


def head():
    # Keep the original chain eye at zero and center the weight below it.
    sphere = creation.icosphere(subdivisions=1, radius=1.67)
    v, n, c, f = flat(sphere.vertices, sphere.faces, STEEL)
    c *= 0.88 + 0.149 * np.sin(np.arange(len(f)).repeat(3)[:, None] * 11)
    parts = [(v, n, c, f)]
    spike = lathe(
        [
            (1.46, 0.384, IRON * 0.48),
            (1.61, 0.38, IRON),
            (1.67, 0.36, STEEL),
            (1.71, 0.295, IRON),
            (1.78, 0.28, STEEL),
            (2.35, 0.025, STEEL * 1.48),
        ],
        7,
    )
    for i in range(3):
        for j in range(4):
            t = (j + i * 0.5) * np.pi / 2
            y = (i - 1) * 0.68
            radius = np.sqrt(1 - y * y)
            target = np.array([[radius * np.cos(t), y, radius * np.sin(t)]])
            R = Rotation.from_rotvec(
                turn(np.array([[0.0, 1.0, 0.0]]), target)[0]
            ).as_matrix()
            parts.append(place(spike, [0, 0, 0], R))
    parts.append(
        lathe(
            [
                (-1.96, 0.29, IRON),
                (-1.82, 0.38, STEEL),
                (-1.58, 0.38, IRON * 0.7),
                (-1.51, 0.49, IRON),
                (1.5, 0.43, IRON),
                (1.67, 0.39, STEEL),
                (1.8, 0.26, IRON),
                (2.25, 0.04, STEEL),
            ],
            12,
        )
    )
    return place(join(parts), [0, 1.904, 0])


def hatchet():
    # Wedge, poll and socket occupy the bounds of the old block head.
    x = np.array([-2.548, -2.36, -1.54, -0.74, -0.47, 0.47, 0.74, 2.32, 2.548])[:, None]
    low = np.array([5.68, 5.75, 6.12, 6.24, 5.93, 5.93, 6.10, 6.10, 6.18])[:, None]
    high = np.array([8.03, 8.02, 7.88, 7.84, 8.0, 8.0, 7.86, 7.86, 7.78])[:, None]
    width = np.array([0.04, 0.12, 0.28, 0.39, 0.61, 0.61, 0.45, 0.45, 0.38])[:, None]
    y = low + (high - low) * np.array([0.06, 0, 0, 0.06, 0.94, 1, 1, 0.94])
    z = width * np.array([1, 0.76, -0.76, -1, -1, -0.76, 0.76, 1])
    colors = np.array(
        [STEEL * 1.55, STEEL * 1.26, STEEL, IRON, STEEL, STEEL, IRON, STEEL, IRON]
    )
    v, n, c, f = tube(y, x, z, colors[:, None])
    return join([handle(True), (v[:, [1, 0, 2]], n[:, [1, 0, 2]], c, f[:, ::-1])])


def replace(a, d, data, bank, px):
    if bank == "WillScarlet":
        pr = a.a.meshes[a.nodes[a.names["Shield"]].mesh].primitives[0]
        v = a.get(pr.attributes.POSITION) * px
        color = a.get(pr.attributes.COLOR_0)
        mask = color[:, 0] > 0.8
        triangles = a.get(pr.indices).reshape(-1, 3)
        f = triangles[mask[triangles].all(1)]
        crest = (
            v[mask],
            a.get(pr.attributes.NORMAL)[mask],
            color[mask, :3],
            (np.cumsum(mask) - 1)[f],
        )
        changes = {
            "Shield": (shield(crest), 0.27, 0.53),
            "Flail": (handle(), 0.16, 0.63),
            "FlailHead": (head(), 0.64, 0.35),
        }
    else:
        changes = {"Hatchet": (hatchet(), 0.35, 0.56)}
    for name, ((v, n, c, f), metal, rough) in changes.items():
        pr = d["meshes"][a.nodes[a.names[name]].mesh]["primitives"][0]
        for field, array in zip(
            ("POSITION", "NORMAL", "COLOR_0"), (v / px, n, c), strict=True
        ):
            pr["attributes"][field] = _attribute(d, data, array)
        pr["indices"] = _attribute(d, data, f.ravel(), True)
        d["materials"][pr["material"]]["pbrMetallicRoughness"].update(
            metallicFactor=metal, roughnessFactor=rough
        )
