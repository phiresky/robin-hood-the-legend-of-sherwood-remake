"""Vertex-coloured halberd and spear in the fitted guard shaft coordinates."""

from itertools import pairwise

import numpy as np

# Measurements in native pixels before the animated scale. The terminal
# metal band must end below the lowest grip even during wide strikes.
BUTT = {"Guard A": (-36.7, 0.55), "Guard B": (-28.65, 0.53)}
BEVEL = {"Guard A": (-36.5, 0.78), "Guard B": (-28.51, 0.741)}
DARK = (73, 67, 60)
STEEL = (107, 103, 95)
EDGE = (179, 174, 157)
RIM = (148, 137, 112)


def profile(bank):
    """Turned wood, fittings and sockets. Each row gives height, radius and sRGB."""
    butt, _ = BUTT[bank]
    if bank == "Guard A":
        shaft = [
            (*BUTT[bank], DARK),
            (*BEVEL[bank], STEEL),
            (butt + 1.55, 0.78, RIM),
            (butt + 1.65, 0.76, DARK),
            (butt + 1.79, 0.78, EDGE),
            (butt + 1.99, 0.78, STEEL),
            (butt + 2.09, 0.68, (197, 162, 100)),
        ]
        for y in np.linspace(butt + 2.6, 18, 11):
            shaft.append(
                (
                    y,
                    0.68 + 0.04 * (y - butt - 2.09) / (18 - butt - 2.09),
                    (231, 192, 125),
                )
            )
        return shaft + [
            (19.9, 0.72, (171, 139, 92)),
            (20, 0.72, DARK),
            (20.5, 1.10, STEEL),
            (20.8, 1.10, RIM),
            (20.9, 1.15, DARK),
            (21.5, 2.7, STEEL),
            (21.7, 2.72, RIM),
            (21.85, 2.68, DARK),
            (22.0, 2.73, STEEL),
            (22.3, 2.77, RIM),
            (22.48, 2.78, EDGE),
            (22.58, 2.46, STEEL),
            (22.9, 1.15, STEEL),
            (23.1, 1, DARK),
            (23.5, 0.75, (109, 91, 67)),
            (26, 0.75, (136, 114, 80)),
            (30, 0.75, (138, 119, 84)),
            (33.4, 0.75, (112, 92, 66)),
            (33.6, 0.84, DARK),
            (33.81, 0.84, RIM),
            (34, 0.84, STEEL),
            (34.5, 1.10, RIM),
            (34.62, 1.1, EDGE),
            (34.74, 1.07, DARK),
            (35, 1.06, STEEL),
            (41, 1.06, STEEL),
            (41.2, 1.07, DARK),
            (41.38, 1.1, EDGE),
            (41.5, 1.1, RIM),
            (42, 0.81, DARK),
            (42.2, 0.81, STEEL),
            (48, 0.55, (107, 93, 76)),
            (54.1, 0.045, EDGE),
        ]
    shaft = [
        (*BUTT[bank], DARK),
        (*BEVEL[bank], STEEL),
        (-28.13, 0.741, RIM),
        (-28.02, 0.72, DARK),
        (-27.92, 0.741, EDGE),
        (-27.81, 0.684, STEEL),
    ]
    for y in np.linspace(-27.75, 26.67, 11):
        shaft.append((y, 0.684, (192, 147, 89)))
    return shaft + [
        (26.78, 0.684, STEEL),
        (26.87, 1.026, RIM),
        (27.06, 1.026, (184, 144, 82)),
        (27.13, 0.995, (103, 77, 53)),
        (27.29, 1.026, (201, 160, 91)),
        (27.417, 1.026, EDGE),
        (27.588, 0.798, DARK),
        (27.72, 0.795, STEEL),
        (29.8, 0.795, (146, 138, 121)),
        (30, 0.775, DARK),
        (30.16, 0.775, EDGE),
        (30.32, 0.775, STEEL),
        (30.75, 0.53, DARK),
    ]


def geometry(bank, px):
    vertices, normals, colors, faces = [], [], [], []

    def patch(points, rgb):
        base = len(vertices)
        a, b, c = np.asarray(points[:3], float)
        normal = np.cross(b - a, c - a)
        smooth = [normal / np.linalg.norm(normal)] * len(points)
        vertices.extend(points)
        normals.extend(smooth)
        colors.extend(rgb)
        for j in range(1, len(points) - 1):
            faces.append((base, base + j, base + j + 1))

    shaft = profile(bank)
    butt = BUTT[bank][0]
    angle = np.arange(32) * (2 * np.pi / 32)
    radial = np.column_stack([np.cos(angle), np.zeros_like(angle), np.sin(angle)])
    rings = []
    for y, r, tint in shaft:
        wood = butt + 2.09 <= y < 20 if bank == "Guard A" else -27.8 < y < 26.78
        gain = (
            1
            + 0.09 * np.sin(angle * 7 + y * 0.10)
            + 0.04 * np.sin(angle * 13 + y * 0.28)
            if wood
            else 1 + 0.038 * np.sin(angle * 5 + y)
        )
        rings.append((r * radial + [0, y, 0], gain[:, None] * tint))
    for (p, c), (q, d) in pairwise(rings):
        slope = np.linalg.norm(p[:, [0, 2]], axis=1) - np.linalg.norm(
            q[:, [0, 2]], axis=1
        )
        n = radial.copy()
        n[:, 1] = slope / (q[:, 1] - p[:, 1])
        n /= np.linalg.norm(n, axis=1, keepdims=True)
        a = len(vertices)
        vertices.extend(p)
        vertices.extend(q)
        normals.extend(n)
        normals.extend(n)
        colors.extend(c)
        colors.extend(d)
        for i in range(len(p)):
            j = (i + 1) % len(p)
            faces.extend(
                [
                    (a + i, a + i + len(p), a + j + len(p)),
                    (a + i, a + j + len(p), a + j),
                ]
            )
    for i, step in [(0, 1), (-1, -1)]:
        cap, tint = rings[i]
        patch(cap[::step], tint[::step])

    def blade(rows, spear=False):
        # Sections run along the cutting edge with a raised spine and
        # sharpened bevels. Rotate the spear sections into the shaft axis.
        prev = None
        for x, y, w, h, tint in rows:
            rim = 0.13 if spear else 0.48
            section = np.array(
                [
                    [x, y + a * w, b * h]
                    for a, b in (
                        (-1, -rim),
                        (-0.78, -0.63),
                        (0, -1),
                        (0.78, -0.63),
                        (1, -rim),
                        (1, rim),
                        (0.78, 0.63),
                        (0, 1),
                        (-0.78, 0.63),
                        (-1, rim),
                    )
                ]
            )
            if spear:
                section = section[:, [1, 0, 2]] * [1, 1, -1]
            rgb = (
                np.asarray(tint) * np.array([1.23, 0.90, 1.08, 0.90, 1.23] * 2)[:, None]
            )
            if prev is None:
                patch(section[::-1], rgb[::-1])
            else:
                p, c = prev
                for i in range(len(p)):
                    j = (i + 1) % len(p)
                    patch(
                        [p[i], p[j], section[j], section[i]],
                        [c[i], c[j], rgb[j], rgb[i]],
                    )
            prev = section, rgb
        patch(section, rgb)

    if bank == "Guard A":
        blade(
            [
                (-6.90, 38, 6.1, 0.038, EDGE),
                (-6.45, 38, 5.7, 0.19, (158, 152, 138)),
                (-6.30, 38, 5.54, 0.27, STEEL),
                (-5.85, 38, 5.09, 0.36, (113, 111, 101)),
                (-4.65, 38, 4.02, 0.51, STEEL),
                (-2.85, 38, 2.59, 0.65, (103, 99, 91)),
                (-1.6, 38, 1.98, 0.77, STEEL),
                (0, 38, 1.94, 0.82, DARK),
            ]
        )
        blade(
            [
                (0, 38, 1.72, 0.77, DARK),
                (2.24, 38, 1.67, 0.75, STEEL),
                (2.5, 38, 1.72, 0.77, RIM),
                (2.78, 38, 1.72, 0.77, STEEL),
                (3, 38, 1.45, 0.66, EDGE),
            ]
        )
    else:
        blade(
            [
                (30.18, 0, 0.49, 0.49, DARK),
                (30.78, 0, 1.16, 0.52, (174, 170, 155)),
                (32, 0, 1.11, 0.51, (187, 183, 170)),
                (35.5, 0, 0.98, 0.42, (158, 151, 131)),
                (38.96, 0, 0.76, 0.29, (149, 132, 107)),
                (40.3, 0, 0.02, 0.02, RIM),
            ],
            spear=True,
        )
    return (
        np.asarray(vertices) / px,
        np.asarray(normals),
        (np.clip(colors, 0, 255) / 255) ** 2.2,
        np.asarray(faces),
    )
