"""Forged blade, wrapped grip and leather scabbard in character-height units."""

from itertools import pairwise

import numpy as np

_BRASS = (0.53, 0.32, 0.098)
_PATINA = (0.24, 0.12, 0.033)
_IRON = (0.14, 0.155, 0.175)
_LEATHER = (0.088, 0.034, 0.014)
_EDGE = (0.81, 0.86, 0.9)


class _Mesh:
    def __init__(self):
        self.vertices = []
        self.faces = []

    def face(self, points, color):
        v = np.asarray(points, dtype=float)
        normal = np.cross(v[1] - v[0], v[2] - v[0])
        normal /= np.linalg.norm(normal)
        start = len(self.vertices)
        self.vertices.extend((*point, *normal, *color) for point in v)
        for i in range(1, len(v) - 1):
            self.faces.append((start, start + i, start + i + 1))

    def loft(self, profile, colors, sides=12, cap=True, offset=(0, 0, 0)):
        # Each station is a ring around the local Y axis. Reversing the
        # direction of travel turns the rim back inside the blade channel.
        angle = np.arange(sides) * 2 * np.pi / sides
        rings = [
            np.column_stack((x * np.cos(angle), np.full(sides, y), z * np.sin(angle)))
            + offset
            for y, x, z in profile
        ]
        for lower, upper, color in zip(rings[:-1], rings[1:], colors, strict=True):
            for i in range(sides):
                self.face([lower[i - 1], upper[i - 1], upper[i], lower[i]], color)
        if cap:
            self.face(rings[0], colors[0])
            self.face(rings[-1][::-1], colors[-1])

    def build(self, height):
        data = np.asarray(self.vertices, dtype="<f4")
        data[:, :3] *= height
        return (
            data[:, :3],
            data[:, 3:6],
            data[:, 6:],
            np.array(self.faces, dtype="<u2").ravel(),
        )


def scabbard(height, *, full_depth=False):
    mesh = _Mesh()
    # The chape closes below the blade point. A rolled mouth and dark
    # interior stay visible once the blade has cleared the belt.
    # A fully seated blade requires a little clearance for its swept guard
    # and a tapered channel all the way to the chape.
    lip = -0.0045 if full_depth else 0
    lining = (
        [(-0.287, 0.0141, 0.0068), (-0.365, 0.0111, 0.0059), (-0.399, 0.0045, 0.003)]
        if full_depth
        else [(-0.037, 0.017, 0.008)]
    )
    mesh.loft(
        [
            (-0.414, 0.004, 0.003),
            (-0.406, 0.010, 0.007),
            (-0.382, 0.015, 0.010),
            (-0.378, 0.015, 0.010),
            (-0.376, 0.014, 0.009),
            (-0.036, 0.020, 0.011),
            (-0.032, 0.021, 0.012),
            (-0.018, 0.021, 0.012),
            (-0.016, 0.020, 0.011),
            (-0.008 + lip, 0.020, 0.011),
            (-0.006 + lip, 0.022, 0.013),
            (lip, 0.022, 0.013),
            (lip, 0.017, 0.008),
            *lining,
        ],
        [
            _BRASS,
            _IRON,
            _BRASS,
            _PATINA,
            _LEATHER,
            _PATINA,
            (0.047, 0.015, 0.005),
            _PATINA,
            _LEATHER,
            _BRASS,
            _PATINA,
            _BRASS,
            *[(0.010, 0.006, 0.003)] * len(lining),
        ],
    )
    for side in (-1, 1):
        for x in (-0.011, 0.011):
            mesh.loft(
                [(-0.002, 0.001, 0.001), (0, 0.002, 0.002), (0.002, 0.001, 0.001)],
                [_PATINA, _BRASS],
                8,
                offset=(x, -0.025, side * 0.010),
            )
    return mesh.build(height)


def hanger(px):
    """Short leather tab from the two collar studs into the belt."""
    mesh = _Mesh()
    a, b = 0.57, 0.126
    xz = np.array(
        [
            [a, b - 0.055],
            [a - 0.063, b],
            [-a + 0.063, b],
            [-a, b - 0.055],
            [-a, -b + 0.055],
            [-a + 0.063, -b],
            [a - 0.063, -b],
            [a, -b + 0.055],
        ]
    )
    rings = []
    for y, k in [
        (-0.055, 0.79),
        (0.03, 0.93),
        (0.18, 1),
        (2.81, 1),
        (3, 0.93),
        (3.10, 0.77),
    ]:
        rings.append(np.c_[xz[:, 0] * k, np.full(8, y), xz[:, 1]])
    leather = np.array([0.069, 0.026, 0.012])
    for p, q in pairwise(rings):
        for i, light in enumerate((0.58, 1.58, 1.0, 1.4, 0.62, 1.62, 1.0, 1.41)):
            mesh.face([p[i - 1], q[i - 1], q[i], p[i]], leather * light)
    mesh.face(rings[0], leather * 0.77)
    mesh.face(rings[-1][::-1], leather * 0.81)
    return mesh.build(1 / px)


def sword(height, great):
    mesh = _Mesh()
    reach = 0.094 if great else 0.060
    # Octagonal grip with raised winding and brass ferrules.
    mesh.loft(
        [
            (-reach - 0.017, 0.006, 0.006),
            (-reach - 0.010, 0.016, 0.014),
            (-reach + 0.005, 0.016, 0.014),
            (-reach + 0.009, 0.010, 0.010),
            (-reach + 0.014, 0.010, 0.010),
            (reach - 0.010, 0.011, 0.011),
            (reach - 0.005, 0.012, 0.012),
        ],
        [_BRASS, _IRON, _BRASS, _PATINA, _LEATHER, _BRASS],
    )
    for y in np.arange(-reach + 0.016, reach - 0.014, 0.012):
        mesh.loft(
            [
                (y, 0.0106, 0.0106),
                (y + 0.002, 0.0115, 0.0115),
                (y + 0.004, 0.0106, 0.0106),
            ],
            [(0.136, 0.062, 0.022), (0.056, 0.018, 0.008)],
            8,
        )
    width = 0.074 if great else 0.0565
    # Swept guard with a reinforced center and rounded terminals.
    sections = []
    for t in (-1, -0.95, -0.85, -0.35, -0.2, 0.2, 0.35, 0.85, 0.95, 1):
        y = reach + 0.007 * t * t
        dy = 0.008 if 0.2 < abs(t) < 1 else 0.006
        z = 0.011 - 0.004 * abs(t)
        sections.append(
            np.array(
                [
                    [t * width, y + u * dy, v * z]
                    for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1))
                ]
            )
        )
    for i, (l, r) in enumerate(pairwise(sections)):
        for j in range(4):
            mesh.face(
                [l[j - 1], l[j], r[j], r[j - 1]],
                _BRASS if i in (0, 1, 3, 4, 5, 7, 8) else _IRON,
            )
    mesh.face(sections[0][::-1], _PATINA)
    mesh.face(sections[-1], _PATINA)
    # Parallel bevels surround a narrow fuller on each face.
    radius = 0.0225 if great else 0.0145
    length = 0.52 if great else 0.4
    section = [
        (-1, 0),
        (-0.69, 0.75),
        (-0.32, 1),
        (-0.20, 0.60),
        (0.20, 0.60),
        (0.32, 1),
        (0.69, 0.75),
        (1, 0),
    ]
    colors = [
        _EDGE,
        (0.63, 0.67, 0.72),
        (0.43, 0.48, 0.55),
        (0.29, 0.34, 0.40),
        (0.45, 0.49, 0.56),
        (0.67, 0.70, 0.75),
        _EDGE,
    ]
    for side in (-1, 1):
        rings = [
            np.array(
                [
                    (
                        x * radius * w,
                        reach + length * t,
                        side * z * (0.008 if great else 0.005) * h,
                    )
                    for x, z in section
                ]
            )
            for t, w, h in ((0, 1, 1), (0.71, 0.83, 0.90), (0.90, 0.59, 0.80))
        ]
        for lower, upper in pairwise(rings):
            for i, color in enumerate(colors):
                face = [lower[i], lower[i + 1], upper[i + 1], upper[i]]
                mesh.face(face[::side], color)
        tip = [0, reach + length, 0]
        for i, color in enumerate(colors):
            mesh.face([rings[-1][i], rings[-1][i + 1], tip][::side], color)
    return mesh.build(height)
