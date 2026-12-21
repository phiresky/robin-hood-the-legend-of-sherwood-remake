"""Build a segmented horse in Z-up coordinates, facing negative Y."""

from math import cos, pi, sin

import numpy as np

COLORS = {
    "bay": "552e27",
    "chestnut": "633429",
    "hock": "4a271f",
    "mane": "28181a",
    "hoof": "2e2422",
    "nose": "523029",
    "eye": "110e0b",
    "glint": "e8ce9a",
    "tack": "301f1a",
    "bridle": "4c3021",
    "brass": "ba8636",
    "pad": "525145",
    "piping": "aa8858",
    "thread": "746043",
    "silver": "c6b995",
    "silk": "463030",
    "tuft": "352322",
    "lining": "80583c",
    "seat": "56321e",
    "oak": "855632",
    "plank": "a47746",
    "ash": "b98e54",
    "iron": "4b4746",
    "pale": "d4ac66",
    "rope": "9b7549",
}


class Part:
    def __init__(self):
        self.v = []
        self.faces = []
        self.tags = []

    def face(self, vertices, mat):
        self.faces.append(vertices)
        self.tags.append(mat)

    def tube(self, mat, rows, n=10, axis="z", closed=False):
        first = len(self.v)
        for k, r in enumerate(rows):
            x, y, z, a, *d = r
            b = d[0] if d else a
            for i in range(n):
                u = 2 * pi * i / n + (pi / 4 if n == 4 else 0)
                c, s = a * cos(u), b * sin(u)
                if axis == "y":
                    v = (x + c, y, z - s)
                elif axis == "x":
                    v = (x, y + c, z + s)
                elif axis == "wheel":
                    v = (
                        x + b * sin(u),
                        y + (a * cos(u)) * cos(z),
                        (a * cos(u)) * sin(z),
                    )
                else:
                    v = (x + c, y + s, z)
                self.v.append(v)
        for k in range(len(rows) if closed else len(rows) - 1):
            o = first + k * n
            p = first + ((k + 1) % len(rows)) * n
            for i in range(n):
                j = (i + 1) % n
                self.face((o + i, o + j, p + j, p + i), mat)
        if not closed:
            self.face(tuple(range(first + n - 1, first - 1, -1)), mat)
            self.face(
                tuple(range(first + n * (len(rows) - 1), first + n * len(rows))), mat
            )

    def rod(self, mat, a, b, r, n=6):
        a, b = np.asarray(a), np.asarray(b)
        w = (b - a) / np.linalg.norm(b - a)
        u = np.cross(w, np.eye(3)[np.argmin(abs(w))])
        u *= r / np.linalg.norm(u)
        v = np.cross(w, u)
        o = len(self.v)
        for p in (a, b):
            for i in range(n):
                self.v.append(
                    tuple(p + u * cos(2 * pi * i / n) + v * sin(2 * pi * i / n))
                )
        for i in range(n):
            j = (i + 1) % n
            self.face((o + i, o + j, o + n + j, o + n + i), mat)
        self.face(tuple(range(o + n - 1, o - 1, -1)), mat)
        self.face(tuple(range(o + n, o + 2 * n)), mat)

    def finish(self, parts, name, pivot=(0, 0, 0)):
        parts.append((name, pivot, self.v, self.faces, self.tags))


def horse():
    parts = []
    b = Part()
    b.tube(
        "bay",
        [
            (0, y, z, w, h)
            for y, z, w, h in [
                (-0.93, 1.14, 0.08, 0.105),
                (-0.83, 1.17, 0.23, 0.26),
                (-0.61, 1.17, 0.31, 0.36),
                (-0.39, 1.15, 0.305, 0.34),
                (-0.07, 1.106, 0.334, 0.347),
                (0.30, 1.145, 0.30, 0.31),
                (0.55, 1.18, 0.332, 0.344),
                (0.73, 1.185, 0.29, 0.315),
                (0.88, 1.17, 0.19, 0.246),
                (0.93, 1.165, 0.079, 0.12),
            ]
        ],
        12,
        "y",
    )
    b.tube(
        "chestnut",
        [
            (0, y, z, w, h)
            for y, z, w, h in [
                (-0.64, 1, 0.20, 0.21),
                (-0.7, 1.29, 0.24, 0.31),
                (-0.775, 1.48, 0.183, 0.31),
                (-0.887, 1.68, 0.145, 0.245),
                (-1.01, 1.855, 0.11, 0.16),
                (-1.078, 1.94, 0.075, 0.09),
            ]
        ],
    )
    b.tube(
        "mane",
        [
            (0, -0.4, 1.45, 0.07, 0.07),
            (0.02, -0.58, 1.65, 0.086, 0.093),
            (0.04, -0.78, 1.86, 0.079, 0.115),
            (0, -1.0, 2, 0.057, 0.079),
        ],
        7,
    )
    for j in range(13):
        t = j / 12
        y = -0.52 - 0.47 * t
        z = 1.63 + 0.39 * t
        for sign in (-1, 1):
            d = 0.79 + 0.25 * sin(2.4 * j + sign)
            b.tube(
                "tuft" if j % 4 else "mane",
                [
                    (0.155 * sign, y + 0.05, z - d * 0.22, 0.009, 0.012),
                    (0.13 * sign, y + 0.035, z - d * 0.12, 0.028, 0.05),
                    (0.057 * sign, y, z - 0.016, 0.05, 0.058),
                ],
                7,
            )
    tail = Part()
    for j in range(10):
        u = 2 * pi * j / 10
        tx = 0.066 * cos(u)
        ty = 0.061 * sin(u)
        tail.tube(
            "tuft" if j % 2 else "mane",
            [
                (tx * 0.71, 1.015 + ty, 0.124 + 0.074 * sin(j * 2.7), 0.009),
                (0.021 + tx, 1.013 + ty, 0.323, 0.026),
                (-0.02 + tx, 1.058 + ty, 0.74, 0.032),
                (tx * 0.63, 1.012 + ty * 0.75, 1.21, 0.029),
                (tx * 0.38, 0.86 + ty * 0.5, 1.357, 0.021),
            ],
            7,
        )
    tail.tube(
        "mane",
        [
            (0, 0.97, 0.185, 0.05, 0.024),
            (0.02, 1.02, 0.37, 0.09, 0.07),
            (-0.02, 1.062, 0.69, 0.08, 0.071),
            (0, 1.02, 1.18, 0.062, 0.060),
            (0, 0.86, 1.406, 0.064, 0.08),
        ],
        8,
    )
    tail.finish(parts, "tail", (0, 0.87, 1.358))
    for s in (-1, 1):
        for y in [-0.27, 0.23]:
            b.rod("tack", (0, y, 1.48), (s * 0.325, y, 1.17), 0.032)
        b.rod("tack", (s * 0.328, -0.27, 1.19), (s * 0.173, -0.265, 0.82), 0.041)
        b.rod("tack", (s * 0.229, -0.11, 1.45), (s * 0.37, -0.115, 0.91), 0.018)
        b.rod("silver", (s * 0.372, -0.231, 0.892), (s * 0.372, -0.002, 0.892), 0.017)
        for k in (-1, 1):
            b.rod(
                "silver",
                (s * 0.372, -0.116 + k * 0.115, 0.895),
                (s * 0.375, -0.116 + k * 0.055, 1.023),
                0.012,
            )
            b.rod(
                "silver",
                (s * 0.375, -0.116 + k * 0.055, 1.023),
                (s * 0.375, -0.116, 1.043),
                0.012,
            )
        for j in range(4):
            x = s * (0.355 - j * 0.005)
            b.rod(
                "piping" if not j else "thread",
                (x, -0.32, 1.11 + j * 0.018),
                (x, 0.32, 1.11 + j * 0.018),
                0.009,
            )
        for j in range(13):
            y = (j - 6) * 0.047
            b.rod(
                "piping",
                (s * 0.347, y - 0.012, 1.213),
                (s * 0.347, y + 0.012, 1.232),
                0.005,
            )
        for y in (-0.323, 0.323):
            b.rod("piping", (s * 0.355, y, 1.113), (s * 0.272, y, 1.386), 0.008)
            b.rod("piping", (s * 0.272, y, 1.386), (s * 0.127, y, 1.487), 0.008)
        b.rod("tack", (s * 0.369, -0.114, 1.036), (s * 0.325, -0.102, 1.408), 0.022)
        b.rod("lining", (s * 0.312, -0.478, 1.14), (s * 0.213, -0.84, 1.114), 0.036)
        b.rod("lining", (s * 0.213, -0.84, 1.114), (0, -0.933, 1.083), 0.036)
        for j in range(6):
            b.rod(
                "brass",
                (s * (0.312 - j * 0.016), -0.49 - j * 0.061, 1.14 - j * 0.004),
                (s * (0.348 - j * 0.016), -0.512 - j * 0.061, 1.14 - j * 0.004),
                0.011,
            )
        b.rod("bridle", (s * 0.255, -0.196, 1.47), (s * 0.264, -0.69, 1.36), 0.012)
        b.rod("bridle", (s * 0.264, -0.69, 1.36), (s * 0.101, -1.34, 1.61), 0.012)
    b.tube(
        "pad",
        [
            (x, 0, z, 0.43, h)
            for x, z, h in [
                (-0.343, 1.135, 0.03),
                (-0.274, 1.372, 0.037),
                (-0.134, 1.463, 0.033),
                (0.134, 1.463, 0.033),
                (0.274, 1.372, 0.037),
                (0.343, 1.135, 0.03),
            ]
        ],
        16,
        "x",
    )
    b.tube(
        "seat",
        [
            (0, y, z, w, h)
            for y, z, w, h in [
                (-0.29, 1.55, 0.18, 0.091),
                (-0.17, 1.48, 0.239, 0.062),
                (0.086, 1.475, 0.236, 0.055),
                (0.27, 1.567, 0.208, 0.097),
            ]
        ],
        8,
        "y",
    )
    b.finish(parts, "body and saddle")
    h = Part()
    h.tube(
        "bay",
        [
            (0, y, z, w, r)
            for y, z, w, r in [
                (-1.48, 1.57, 0.078, 0.084),
                (-1.38, 1.627, 0.093, 0.092),
                (-1.27, 1.765, 0.11, 0.145),
                (-1.16, 1.814, 0.142, 0.197),
                (-1.07, 1.842, 0.134, 0.165),
                (-0.99, 1.82, 0.095, 0.099),
            ]
        ],
        10,
        "y",
    )
    h.tube(
        "nose",
        [
            (0, -1.54, 1.568, 0.066, 0.059),
            (0, -1.497, 1.577, 0.102, 0.089),
            (0, -1.416, 1.604, 0.099, 0.098),
        ],
        8,
        "y",
    )
    for s in (-1, 1):
        h.tube(
            "bay",
            [
                (0.063 * s, -1.103, 1.933, 0.052, 0.056),
                (0.081 * s, -1.1, 2.025, 0.044, 0.047),
                (0.105 * s, -1.126, 2.152, 0.008, 0.009),
            ],
            6,
        )
        for y, z, x, r in [(-1.23, 1.855, 0.129, 0.027), (-1.488, 1.602, 0.097, 0.016)]:
            h.rod("eye", (s * (x - 0.022), y, z), (s * (x + 0.004), y, z), r, 8)
        h.rod("glint", (s * 0.131, -1.239, 1.864), (s * 0.135, -1.239, 1.864), 0.007)
        h.rod("tack", (s * 0.104, -1.34, 1.61), (s * 0.15, -1.12, 1.904), 0.016)
        h.rod("tack", (s * 0.15, -1.12, 1.904), (s * 0.073, -1.062, 1.992), 0.021)
        h.rod("tack", (s * 0.104, -1.34, 1.61), (s * 0.078, -1.439, 1.705), 0.016)
        for j in range(12):

            def ring(a, s=s):
                return (s * 0.129, -1.34 + 0.048 * cos(a), 1.586 + 0.048 * sin(a))

            h.rod("silver", ring(j * pi / 6), ring((j + 1) * pi / 6), 0.007)
        h.tube(
            "silk",
            [
                (s * 0.066, -1.157, 1.973, 0.013, 0.008),
                (s * 0.084, -1.142, 2.025, 0.028, 0.013),
                (s * 0.104, -1.14, 2.125, 0.003, 0.009),
            ],
            6,
        )
        h.rod("tack", (s * 0.126, -1.183, 1.948), (s * 0.084, -1.253, 1.945), 0.013)
        h.rod("tack", (s * 0.084, -1.253, 1.945), (0, -1.28, 1.94), 0.013)
        h.rod(
            "brass", (s * 0.136, -1.187, 1.939), (s * 0.149, -1.187, 1.939), 0.021, 10
        )
        h.rod("brass", (s * 0.101, -1.34, 1.61), (s * 0.119, -1.34, 1.61), 0.031, 9)
    h.rod("tack", (-0.08, -1.439, 1.705), (0.08, -1.439, 1.705), 0.016)
    h.tube(
        "mane",
        [
            (0.035, -1.286, 1.909, 0.017, 0.024),
            (0, -1.214, 1.99, 0.083, 0.05),
            (0, -1.114, 2.027, 0.058, 0.086),
        ],
        7,
    )
    h.finish(parts, "head", (0, -1.03, 1.82))
    for side in (-1, 1):
        for front in (True, False):
            x = 0.174 * side
            y = -0.604 if front else 0.59
            dy = 0.072 if front else -0.141
            knee_y = y + (0.022 if front else 0.114)
            upper = Part()
            upper.tube(
                "bay",
                [
                    (x, knee_y, 0.50, 0.067, 0.068),
                    (x, y + dy, 0.744, 0.077, 0.089),
                    (x, y - dy * 0.54, 0.967, 0.14, 0.181),
                    (x, y, 1.166, 0.15, 0.217),
                    (x, y, 1.375, 0.098, 0.139),
                ],
                8,
            )
            pivot = (x, y, 1.107)
            upper.finish(parts, "shoulder" if front else "thigh", pivot)
            lower = Part()
            lower.tube(
                "hock",
                [
                    (x, y - 0.024, 0.097, 0.046),
                    (x, y + 0.035, 0.182, 0.06),
                    (x, knee_y, 0.44, 0.047),
                    (x, knee_y, 0.534, 0.067),
                    (x, knee_y, 0.573, 0.07),
                ],
                8,
            )
            lower.tube(
                "hoof",
                [
                    (x, y - 0.039, 0.006, 0.071, 0.105),
                    (x, y - 0.039, 0.033, 0.072, 0.102),
                    (x, y - 0.012, 0.116, 0.058, 0.067),
                ],
                8,
            )
            lower.tube(
                "hoof",
                [
                    (x, y - 0.039, 0.002, 0.071, 0.104),
                    (x, y - 0.039, 0.018, 0.074, 0.108),
                ],
                10,
            )
            lower.tube(
                "hock",
                [
                    (x, y + 0.05, 0.144, 0.034, 0.038),
                    (x, y + 0.052, 0.203, 0.065, 0.07),
                    (x, y + 0.043, 0.241, 0.046, 0.051),
                ],
                10,
            )
            lower.finish(parts, "cannon", (x, knee_y, 0.538))
    return COLORS.copy(), parts
