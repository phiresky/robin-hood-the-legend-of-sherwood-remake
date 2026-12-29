"""Close-up geometry for the Archer's animated longbow and arrow."""

import numpy as np
from reconstruct_bow import _attribute
from trimesh import Trimesh

TIP = 0.356 * 1.78
DEPTH = 0.129 * 1.78
WOOD = np.array([0.50, 0.245, 0.072])
HORN = np.array([0.106, 0.054, 0.025])
LEATHER = np.array([0.18, 0.065, 0.022])
LINEN = np.array([0.65, 0.49, 0.28])
STEEL = np.array([0.50, 0.55, 0.63])


def tube(x, y, z, color):
    """Stitch a sequence of closed cross sections oriented along +Y."""
    x, y, z = np.broadcast_arrays(x, y, z)
    rows, n = x.shape
    v = np.stack([x, y, z], axis=-1).reshape(-1, 3)
    v = np.vstack((v, v[:n].mean(0), v[-n:].mean(0)))
    rgb = np.broadcast_to(color, (rows, n, 3)).reshape(-1, 3)
    rgb = np.vstack((rgb, rgb[:n].mean(0), rgb[-n:].mean(0)))
    a = np.arange((rows - 1) * n)
    b = a + (a % n + 1) % n - a % n
    j = np.arange(n)
    k = (j + 1) % n
    top = n * (rows - 1)
    f = np.vstack(
        (
            np.c_[a, a + n, b],
            np.c_[b, a + n, b + n],
            np.c_[j, k, np.full(n, len(v) - 2)],
            np.c_[k + top, j + top, np.full(n, len(v) - 1)],
        )
    )
    normals = Trimesh(v, f, process=False).vertex_normals
    return v, normals, rgb, f


def bow():
    # Keep the actual grip and string anchor locations fixed. The thin horn
    # tips extend just past the anchor to form a seat for the string loops.
    pos = np.r_[
        np.arange(0.004, 0.084, 0.008),
        0.084,
        0.086,
        0.090,
        0.096,
        0.105,
        0.118,
        np.linspace(0.13, 0.57, 19),
        0.578,
        0.581,
        0.584,
        0.589,
        0.593,
        0.596,
        0.602,
        0.620,
        0.626,
        0.630,
        TIP,
        0.637,
        0.642,
        0.65,
        0.656,
    ]
    y = np.r_[-pos[::-1], pos]
    dist = abs(y)
    r = np.interp(
        dist,
        [
            0,
            0.084,
            0.086,
            0.090,
            0.096,
            0.105,
            0.118,
            0.24,
            0.49,
            0.578,
            0.581,
            0.593,
            0.596,
            0.62,
            0.626,
            0.63,
            TIP,
            0.637,
            0.642,
            0.65,
            0.656,
        ],
        [
            0.0178,
            0.0178,
            0.018,
            0.018,
            0.015,
            0.0145,
            0.0145,
            0.014,
            0.010,
            0.007,
            0.008,
            0.008,
            0.007,
            0.0065,
            0.007,
            0.006,
            0.005,
            0.006,
            0.0065,
            0.004,
            0.002,
        ],
    )
    blend = np.clip((dist - 0.09) / 0.09, 0, 1)
    z = -DEPTH * (y / TIP) ** 2 * blend**2 * (3 - 2 * blend)
    slope = np.gradient(z, y)
    angle = np.arange(16) * np.pi / 8
    back = np.sin(angle) > 0
    # Flatter sapwood back and a rounded belly.
    height = np.sin(angle)[None, :] * (1 - 0.23 * blend[:, None] * back)
    x = r[:, None] * np.cos(angle)
    depth = height * r[:, None] / np.hypot(slope, 1)[:, None]
    color = np.tile(WOOD, (*x.shape, 1))
    color[:, back] = [0.67, 0.43, 0.185]
    color *= 1 + 0.065 * np.sin(17 * angle[None, :, None] + 8 * y[:, None, None])
    color[dist < 0.095] = LEATHER
    color[dist < 0.084] *= (0.78 + 0.21 * np.sin(600 * y[dist < 0.084]))[:, None, None]
    color[dist > 0.578] = HORN
    color[(dist > 0.578) & (dist < 0.596)] = LINEN * 0.76
    color[(dist > 0.084) & (dist < 0.091)] = LINEN * 0.70
    color[np.isclose(dist, TIP)] = LINEN * 0.62
    return tube(x, y[:, None] - depth * slope[:, None], z[:, None] + depth, color)


def lathe(rows, n=12):
    heights, radii, colors = zip(*rows, strict=True)
    angle = np.arange(n) * 2 * np.pi / n
    radius = np.array(radii)[:, None]
    return tube(
        radius * np.cos(angle),
        np.array(heights)[:, None],
        radius * np.sin(angle),
        np.array(colors)[:, None],
    )


def cord():
    # The animation already multiplies the cross section by 1.75.
    return lathe(
        [
            (0, 0.0014, HORN),
            (0.042, 0.0014, HORN),
            (0.052, 0.0011, LINEN),
            (1.60, 0.0011, LINEN),
            (1.61, 0.00125, HORN),
            (1.78, 0.00125, HORN),
        ],
        8,
    )


def arrow():
    # The shaft's animated Y scale is .815/1.841. Leave the nock at the
    # origin and allow another 0.15 local units (6.6 cm) for the extended
    # draw so the steel head remains in front of the supporting fingers.
    shaft = lathe(
        [
            (0, 0.006, HORN),
            (0.041, 0.006, HORN),
            (0.045, 0.005, LINEN),
            (0.095, 0.005, WOOD),
            (0.112, 0.0056, LEATHER),
            (0.13, 0.005, WOOD),
            (0.335, 0.005, WOOD),
            (0.35, 0.0056, LEATHER),
            (0.36, 0.005, WOOD),
            (1.855, 0.005, WOOD),
            (1.866, 0.0062, STEEL * 0.45),
            (1.91, 0.0062, STEEL * 0.50),
        ]
    )
    # Diamond section with a central ridge.
    y = np.array([1.908, 1.918, 1.931, 1.977, 1.991])[:, None]
    x = np.array([0.005, 0.014, 0.013, 0.004, 0.00045])[:, None] * [1, 0, -1, 0]
    z = np.array([0.005, 0.003, 0.004, 0.002, 0.0003])[:, None] * [0, 1, 0, -1]
    head = tube(x, y, z, STEEL)
    parts = [shaft, head]
    for angle in np.arange(3) * 2 * np.pi / 3:
        # A clipped rear edge and tapered leading edge on each feather.
        y = np.array([0.12, 0.148, 0.168, 0.28, 0.345])[:, None]
        high = np.array([0.006, 0.011, 0.011, 0.009, 0.0054])[:, None]
        x = np.where([True, False, False, True], high, 0.004)
        z = np.array([[0.00065, 0.00065, -0.00065, -0.00065]])
        tint = np.array(
            [
                [0.76, 0.69, 0.52],
                [0.65, 0.56, 0.42],
                [0.24, 0.088, 0.028],
                [0.65, 0.56, 0.42],
                [0.8, 0.72, 0.56],
            ]
        )
        c, s = np.cos(angle), np.sin(angle)
        parts.append(tube(c * x - s * z, y, s * x + c * z, tint[:, None]))
    faces = []
    start = 0
    for v, _, _, f in parts:
        faces.append(f + start)
        start += len(v)
    vertices, normals, colors, _ = zip(*parts, strict=True)
    return np.vstack(vertices), np.vstack(normals), np.vstack(colors), np.vstack(faces)


def replace(actor, doc, data, *, sprite=False):
    for name, mesh in [
        ("Bow", bow()),
        ("Arrow", arrow()),
        ("Upper string", cord()),
        ("Lower string", cord()),
    ]:
        if sprite and name != "Arrow":
            continue
        node = actor.nodes[actor.names[name]]
        (primitive,) = doc["meshes"][node.mesh]["primitives"]
        for field, array in zip(
            ("POSITION", "NORMAL", "COLOR_0"), mesh[:3], strict=True
        ):
            primitive["attributes"][field] = _attribute(doc, data, array)
        primitive["indices"] = _attribute(doc, data, mesh[3].ravel(), True)
        material = doc["materials"][primitive["material"]]["pbrMetallicRoughness"]
        material.update(metallicFactor=0.03, roughnessFactor=0.67)
