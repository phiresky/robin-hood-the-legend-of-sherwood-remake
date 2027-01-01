"""Fit Soldier B's two-handed hilt between the closed gauntlets.

The sword mesh has separate sections for the winding, crossguard and
blade. Keep the point in place so every grip uses the same tip trace.
"""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation
from scripts.third_person.actors import Model

from guard_restore_ik import turn
from prop_normals import append, save
from reconstruct_sheath_mesh import sword

# Positions along the blade, in the native scale of the two-handed fighter.
TIP = 35.0
POMMEL_SHIFT = 1.45
GUARD_SHIFT = 0.84
GRIP_RADIUS_SCALE = 0.746
GUARD = 1432
BLADE = 1584


def geometric_normals(points, faces):
    """The loft splits vertices at creases, including the two end caps."""
    a, b, c = points[faces].transpose(1, 0, 2)
    cross = np.cross(b - a, c - a)
    total = np.zeros_like(points, dtype=float)
    for ids in faces.T:
        np.add.at(total, ids, cross)
    length = np.linalg.norm(total, axis=1, keepdims=True)
    if np.any(length <= 1e-12):
        raise ValueError("Degenerate greatsword surface")
    return total / length


def fit(points, normals, indices):
    reference, _, _, faces = sword(1, True)
    if (
        points.shape != reference.shape
        or normals.shape != points.shape
        or not np.array_equal(indices.ravel(), faces)
        or not np.isfinite(points).all()
        or not np.isfinite(normals).all()
        or points[:, 1].max() <= 0
    ):
        raise ValueError("Expected the two-handed sword loft")
    height = points[:, 1].max() / reference[:, 1].max()
    if not np.allclose(points, reference * height, rtol=1e-6, atol=1e-7):
        raise ValueError("Unexpected or already adjusted greatsword")
    pixels = TIP / float(points[:, 1].max())
    original = points.astype(float) * pixels
    out = original.copy()
    # Make room for the heel of the right glove and the left thumb. Keep
    # the pommel head at its old diameter and taper the ferrule into the grip.
    handle = out[:GUARD]
    y = original[:GUARD, 1]
    u = np.clip((y + 4.86) / (4.77 + 4.86), 0, 1)
    handle[:, 1] += u * GUARD_SHIFT - (1 - u) * POMMEL_SHIFT
    s = np.interp(y, [-5.08, -4.86], [1.0, GRIP_RADIUS_SCALE])
    handle[:, [0, 2]] *= s[:, None]
    out[GUARD:BLADE, 1] += GUARD_SHIFT
    blade = out[BLADE:, 1]
    blade += GUARD_SHIFT * (TIP - blade) / (TIP - blade.min())

    # Rotate the existing shading normals by the change of the surface.
    # This preserves the smooth circular bands and the sharp blade bevels.
    tris = faces.reshape(-1, 3)
    old = geometric_normals(original, tris)
    new = geometric_normals(out, tris)
    adjusted = Rotation.from_rotvec(turn(old, new)).apply(normals)
    return (out / pixels).astype("<f4"), adjusted.astype("<f4")


def build(src, dst):
    if dst.resolve() == src.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the rigged source intact")
    model = Model(src)
    doc = model.doc
    binary = bytearray(model.data)
    (node,) = [model.nodes[i] for i in model.props if model.nodes[i]["name"] == "Sword"]
    (part,) = doc["meshes"][node["mesh"]]["primitives"]
    attrs = part["attributes"]
    vertices, normals = fit(
        model.get(attrs["POSITION"]),
        model.get(attrs["NORMAL"]),
        model.get(part["indices"]),
    )
    attrs["POSITION"] = append(doc, binary, attrs["POSITION"], vertices)
    attrs["NORMAL"] = append(doc, binary, attrs["NORMAL"], normals)
    save(model, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
