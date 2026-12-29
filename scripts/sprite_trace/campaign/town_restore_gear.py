"""Town equipment at full model scale, including the open quiver."""

import numpy as np
from archer_restore_wood import (
    HORN,
    LEATHER,
    LINEN,
    WOOD,
    arrow,
    bow,
    cord,
    lathe,
    tube,
)
from reconstruct_bow import _attribute
from scipy.spatial.transform import Rotation


def quiver():
    # Keep the back sling's anchor and the existing five nock positions.
    # Roll the upper lip inward and continue the inner wall to a recessed base.
    trim = np.array([0.42, 0.235, 0.075])
    dark = LEATHER * 0.35
    shell = lathe(
        [
            (-0.3401, 0.046, dark),
            (-0.335, 0.059, HORN),
            (-0.328, 0.065, HORN),
            (-0.322, 0.066, trim),
            (-0.316, 0.066, trim),
            (-0.31, 0.064, HORN),
            (-0.286, 0.065, LEATHER),
            (-0.26, 0.066, LEATHER),
            (-0.258, 0.068, dark),
            (-0.253, 0.069, trim),
            (-0.248, 0.068, HORN),
            (-0.245, 0.067, LEATHER),
            (0.14, 0.082, LEATHER),
            (0.15, 0.084, HORN),
            (0.158, 0.085, trim),
            (0.164, 0.084, HORN),
            (0.17, 0.083, LEATHER),
            (0.21, 0.086, LEATHER),
            (0.213, 0.089, HORN),
            (0.219, 0.09, trim),
            (0.226, 0.09, HORN),
            (0.244, 0.091, LEATHER),
            (0.25, 0.091, HORN),
            (0.257, 0.087, trim),
            (0.257, 0.081, trim),
            (0.253, 0.077, HORN),
            (0.24, 0.076, dark),
            (0.198, 0.074, dark * 0.5),
            (0.14, 0.069, dark * 0.1),
        ],
        24,
    )
    parts = [shell]
    for i, angle in enumerate(np.arange(5) * np.pi * 2 / 5):
        h = 0.4421 + 0.01612 * i
        shaft = lathe(
            [
                (0.13, 0.004, WOOD),
                (0.31, 0.005, WOOD),
                (h - 0.12, 0.0055, LEATHER),
                (h - 0.109, 0.005, WOOD),
                (h - 0.032, 0.005, WOOD),
                (h - 0.027, 0.0056, LEATHER),
                (h - 0.016, 0.0056, LINEN),
                (h, 0.005, HORN),
            ],
            8,
        )
        pieces = [shaft]
        for a in np.arange(3) * 2 * np.pi / 3:
            y = h - np.array([0.11, 0.066, 0.036, 0.023])[:, None]
            x = np.where(
                [True, False, False, True],
                np.array([0.006, 0.010, 0.014, 0.006])[:, None],
                0.004,
            )
            z = np.array([[0.0008, 0.0008, -0.0008, -0.0008]])
            c, s = np.cos(a), np.sin(a)
            tint = np.array([LINEN * 0.75, LINEN, LINEN * 1.25, LEATHER])[:, None]
            pieces.append(tube(c * x - s * z, y, s * x + c * z, tint))
        R = (
            Rotation.from_euler("y", angle).as_matrix()
            @ Rotation.from_euler("z", -0.087).as_matrix()
        )
        for v, n, c, f in pieces:
            v = (v - [0, 0.24, 0]) @ R.T + [
                0.042 * np.cos(angle),
                0.24,
                -0.042 * np.sin(angle),
            ]
            parts.append((v, n @ R.T, c, f))
    v, n, c, f = zip(*parts, strict=True)
    offsets = np.cumsum([0] + [len(q) for q in v[:-1]])
    return (
        np.vstack(v),
        np.vstack(n),
        np.vstack(c),
        np.vstack([tri + start for tri, start in zip(f, offsets, strict=True)]),
    )


def scale_length(geometry, amount):
    v, n, c, f = geometry
    stretch = np.array([1.0, amount, 1.0])
    normals = n / stretch
    return v * stretch, normals / np.linalg.norm(normals, axis=1, keepdims=True), c, f


def replace(a, doc, data, sprite):
    # The town bow uses the same nocks as the archer with a slightly longer
    # cord mesh. Keep its original arrow length and retimed launch velocity.
    changes = {"Arrow": scale_length(arrow(), 1.85086 / 1.991), "Quiver": quiver()}
    if not sprite:
        changes["Bow"] = bow()
        line = scale_length(cord(), 1.79 / 1.78)
        changes.update({"Upper string": line, "Lower string": line})
    for name, (v, n, c, f) in changes.items():
        node = a.nodes[a.names[name]]
        (primitive,) = doc["meshes"][node.mesh]["primitives"]
        for field, values in zip(
            ("POSITION", "NORMAL", "COLOR_0"), (v, n, c), strict=True
        ):
            primitive["attributes"][field] = _attribute(doc, data, values)
        primitive["indices"] = _attribute(doc, data, f.ravel(), True)
        doc["materials"][primitive["material"]]["pbrMetallicRoughness"].update(
            metallicFactor=0.03, roughnessFactor=0.69
        )
