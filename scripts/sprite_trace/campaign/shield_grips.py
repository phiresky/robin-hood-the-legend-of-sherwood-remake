"""Fit Soldier A's two leather grips to the closed gauntlets.

The shield rod and the sword winding have different radii. Keep the
shield brackets, pommel, guard, scabbard seat and blade in place.
"""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation
from scripts.third_person.actors import Model, variant_names

from greatsword_hilt import geometric_normals
from guard_restore_ik import turn
from prop_normals import append, save
from reconstruct_sheath_mesh import sword
from shield_mount import geometry

# Measured radii of the closed finger openings are about 0.44 and 0.55
# native pixels. Leave clearance for the seams and for glTF interpolation.
WINDING = 0.74
CROSSGUARD = 952


def check(points, indices, shape):
    source, _, _, faces = shape
    if (
        points.shape != source.shape
        or not np.array_equal(indices.ravel(), faces.ravel())
        or not np.allclose(points, source, atol=1e-6, rtol=1e-6)
    ):
        raise ValueError("Unexpected or already fitted Soldier A grip")


def handle(points, indices):
    """Refit the cylinder and its raised wraps with their original vertex order."""
    source = geometry(1.0)
    px = np.ptp(source[0][:, 1]) / np.ptp(points[:, 1])
    check(points * px, indices, source)
    fitted, _, _, faces = geometry(px, winding=WINDING)
    if not np.array_equal(indices.ravel(), faces.ravel()):
        raise ValueError("The shield grip topology changed")
    return fitted.astype("<f4")


def hilt(points, normals, indices):
    """Taper the leather into each metal ferrule without moving the fittings."""
    unit = sword(1, False)[0]
    height = points[:, 1].max() / unit[:, 1].max()
    if not np.isfinite(height) or height <= 0 or normals.shape != points.shape:
        raise ValueError("Invalid sword dimensions")
    check(points, indices, sword(height, False))
    out = points.astype(float)
    grip = out[:CROSSGUARD]
    at = grip[:, 1] / height
    scale = np.interp(at, [-0.055, -0.051, 0.050, 0.055], [1, WINDING, WINDING, 1])
    grip[:, [0, 2]] *= scale[:, None]
    faces = indices.reshape(-1, 3)
    old = geometric_normals(points.astype(float), faces)
    new = geometric_normals(out, faces)
    shading = Rotation.from_rotvec(turn(old, new)).apply(normals)
    return out.astype("<f4"), shading.astype("<f4")


def build(src, dst):
    if dst.resolve() == src.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the rigged source intact")
    model = Model(src)
    doc = model.doc
    if variant_names(doc, "Soldier A") != [f"Soldier A{i:02}" for i in range(6)]:
        raise ValueError("Expected Soldier A with six uniform choices")
    binary = bytearray(model.data)
    props = {
        model.nodes[i]["name"]: doc["meshes"][model.nodes[i]["mesh"]]["primitives"]
        for i in model.props
    }
    _, grip = props["Shield"]
    (blade,) = props["Sword"]
    attrs = grip["attributes"]
    winding = handle(model.get(attrs["POSITION"]), model.get(grip["indices"]))
    attrs["POSITION"] = append(doc, binary, attrs["POSITION"], winding)
    attrs = blade["attributes"]
    points, normals = hilt(
        model.get(attrs["POSITION"]),
        model.get(attrs["NORMAL"]),
        model.get(blade["indices"]),
    )
    attrs["POSITION"] = append(doc, binary, attrs["POSITION"], points)
    attrs["NORMAL"] = append(doc, binary, attrs["NORMAL"], normals)
    save(model, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
