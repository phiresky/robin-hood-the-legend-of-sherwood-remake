"""An open Archer quiver with a stitched hide, bound rims and five arrows."""

import numpy as np

from archer_restore_wood import HORN, LEATHER, LINEN, WOOD, lathe, tube

# Work in the same units as the animated case. The base, rolled lip and
# nocks can support the model when lying on the ground.
HIDE = np.array([0.081, 0.036, 0.016])
SEAM = np.array([0.028, 0.011, 0.004])
EDGE = np.array([0.213, 0.103, 0.035])
THREAD = np.array([0.381, 0.238, 0.086])
# Leave room for the point of a drawn arrow between the five stored shafts.
FLOOR = -0.183


def case():
    # Return down the inner wall to the recessed floor. A flat cap across
    # the rim would hide the arrow shafts when looking into the case.
    profile = [
        (-0.19, 0.050, SEAM),
        (-0.188, 0.050, LEATHER),
        (-0.185, 0.050, EDGE),
        (-0.181, 0.0498, HIDE),
        (-0.174, 0.0497, HIDE),
        (-0.172, 0.0497, EDGE),
        (-0.170, 0.0495, SEAM),
        (-0.169, 0.0478, SEAM),
        (-0.161, 0.048, HIDE),
        (-0.120, 0.048, HIDE),
        (-0.041, 0.048, HIDE),
        (0.046, 0.048, HIDE),
        (0.098, 0.048, HIDE),
        (0.112, 0.048, HIDE),
        (0.118, 0.048, SEAM),
        (0.119, 0.050, SEAM),
        (0.121, 0.051, EDGE),
        (0.124, 0.051, HIDE),
        (0.133, 0.051, HIDE),
        (0.136, 0.051, EDGE),
        (0.138, 0.051, SEAM),
        (0.139, 0.051, HIDE),
        (0.143, 0.051, EDGE),
        (0.144, 0.051, EDGE),
        (0.144, 0.046, LEATHER),
        (0.143, 0.045, HIDE),
        (0.137, 0.044, SEAM),
        (0.109, 0.044, SEAM * 0.56),
        (FLOOR + 0.001, 0.044, SEAM * 0.23),
        (FLOOR, 0.042, SEAM * 0.21),
    ]
    heights, radii, colors = zip(*profile, strict=True)
    # Subdivide each straight side of the sixteen-sided support rings.
    # This preserves the fitted support distances in arbitrary rotations.
    t = np.arange(32) * np.pi / 16
    radius = np.array(radii)[:, None] * np.where(
        np.arange(32) % 2, np.cos(np.pi / 16), 1.0
    )
    paint = np.broadcast_to(np.array(colors)[:, None], (len(profile), 32, 3)).copy()
    runs = (np.array(heights) >= -0.161) & (np.array(heights) <= 0.112)
    grain = (
        1.0
        + 0.093 * np.sin(t[None, :] * 7 + np.arange(len(profile))[:, None] * 1.17)
        + 0.058 * np.cos(t * 11)
    )
    paint[runs] *= grain[runs, :, None]
    paint[runs, 0] = SEAM
    for j in (4, 18):
        paint[j, ::2] = THREAD
    return tube(
        radius * np.cos(t), np.array(heights)[:, None], radius * np.sin(t), paint
    )


def arrows():
    # Turn the two facing vanes away from each other. The working arrow
    # tilts through this gap as its point passes the rim.
    for j, roll in enumerate(np.deg2rad([0, 58, -24, 33, 44])):
        h = 0.247 + j * 0.009
        yaw = -j * 2 * np.pi / 5
        pivot = np.array([0.032 * np.cos(yaw), h, 0.032 * np.sin(yaw)])
        # Rest every shaft on the floor, leaving the central channel clear.
        shaft = lathe(
            [
                (FLOOR, 0.004, SEAM),
                (0.136, 0.004, WOOD * 0.45),
                (0.148, 0.004, WOOD),
                (h - 0.074, 0.004, WOOD),
                (h - 0.070, 0.0043, LEATHER),
                (h - 0.068, 0.0043, LINEN),
                (h - 0.010, 0.004, WOOD),
                (h - 0.008, 0.0042, LEATHER),
                (h - 0.006, 0.0042, LINEN),
                (h - 0.004, 0.0042, HORN),
                (h, 0.004, HORN),
            ],
            8,
        )
        v, n, c, f = shaft
        yield v + pivot * [1.0, 0.0, 1.0], n, c, f
        for angle in yaw + roll + np.arange(3) * 2 * np.pi / 3:
            y = np.array([-0.068, -0.057, -0.028, -0.021, -0.016, -0.010])[:, None]
            height = np.array([0.0042, 0.011, 0.015, 0.0155, 0.016, 0.0058])[:, None]
            x = np.where([True, False, False, True], height, 0.0035)
            z = np.array([[0.00065, 0.00065, -0.00065, -0.00065]])
            feather = np.array(
                [
                    [0.79, 0.66, 0.43],
                    [0.50, 0.43, 0.27],
                    [0.69, 0.56, 0.37],
                    [0.22, 0.073, 0.026],
                    [0.78, 0.69, 0.52],
                    [0.85, 0.76, 0.62],
                ]
            )
            c, s = np.cos(angle), np.sin(angle)
            v, n, rgb, f = tube(c * x - s * z, y, s * x + c * z, feather[:, None])
            yield v + pivot, n, np.minimum(1.0, rgb * 1.21), f


def quiver():
    parts = [case(), *arrows()]
    starts = np.cumsum([0] + [len(p[0]) for p in parts[:-1]])
    verts, normals, colors, faces = zip(*parts, strict=True)
    tri = np.vstack([f + s for f, s in zip(faces, starts, strict=True)])
    return np.vstack(verts) * 1.78, np.vstack(normals), np.vstack(colors), tri


def replace(model, edits):
    doc = model.doc
    (node,) = [v for v in doc["nodes"] if v.get("name") == "Quiver"]
    (p,) = doc["meshes"][node["mesh"]]["primitives"]
    attrs = p["attributes"]
    if set(attrs) != {"POSITION", "NORMAL", "COLOR_0"} or model.get(
        attrs["POSITION"]
    ).shape != (312, 3):
        raise ValueError("Expected the Archer's plain quiver")
    mesh = quiver()
    for index, buf in zip(
        (attrs["POSITION"], attrs["NORMAL"], attrs["COLOR_0"], p["indices"]),
        mesh,
        strict=True,
    ):
        is_tri = index == p["indices"]
        acc = doc["accessors"][index]
        view = acc["bufferView"]
        if (
            acc["componentType"] != (5123 if is_tri else 5126)
            or acc.get("byteOffset", 0)
            or "byteStride" in doc["bufferViews"][view]
            or view in edits
            or sum(v.get("bufferView") == view for v in doc["accessors"]) != 1
        ):
            raise ValueError("Expected distinct, tightly packed quiver attributes")
        arr = np.asarray(
            buf.ravel() if is_tri else buf, dtype="<u2" if is_tri else "<f4"
        )
        acc.update(
            count=len(arr),
            min=np.atleast_1d(arr.min(0)).tolist(),
            max=np.atleast_1d(arr.max(0)).tolist(),
        )
        edits[view] = arr.tobytes()
    material = doc["materials"][p["material"]]["pbrMetallicRoughness"]
    material.update(metallicFactor=0.02, roughnessFactor=0.69)
