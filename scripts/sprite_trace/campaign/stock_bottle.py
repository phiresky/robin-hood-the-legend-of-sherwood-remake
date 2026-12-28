"""Attach a bottle to a soldier's free palm at the pickup event."""

import numpy as np
from scipy.spatial.transform import Rotation

from arsenal import trimesh
from carryfit import subset
from halberd import prop_scale
from hood_fit import add_prop
from precision_feet import world
from repair_cast import append_track, save, tracks_for, validate


def bottle(px):
    # Radial profile in native sprite pixels from the base to the lip.
    profile = [
        (0, -4.8),
        (1.6, -4.8),
        (1.95, -4.5),
        (1.95, -1.45),
        (1.75, -0.85),
        (0.91, -0.1),
        (0.82, 0.25),
        (0.82, 3.0),
        (1.05, 3.1),
        (1.05, 3.65),
        (0.55, 3.65),
        (0.55, 2),
        (0, 2),
    ]
    mesh = trimesh.creation.revolve(profile, sections=16)
    mesh.apply_transform(trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0]))
    rgb = np.tile([0.34, 0.116, 0.032], (len(mesh.vertices), 1))
    rgb[mesh.vertices[:, 1] < -4.3] = [0.14, 0.055, 0.012]
    rgb[mesh.vertices[:, 1] > 2.4] = [0.47, 0.226, 0.069]
    return mesh.vertices / px, mesh.vertex_normals, rgb, mesh.faces


def put(src, dest):
    if src.resolve() == dest.resolve() or not src.stem.startswith(
        ("Crossbowman", "Guard A", "Guard B", "Soldier A", "Archer")
    ):
        raise ValueError(
            "Use an archer, crossbowman, guard or shield soldier and a separate output"
        )
    a, d = subset(src, ("DrinkingAle",))
    px = prop_scale(a, src.stem)
    (c,) = a.a.animations
    raw = next(x for x in d["animations"] if x["name"] == c.name)
    if (
        len(c.extras["frames"]) != 10
        or c.extras["actionDone"] != 3
        or c.extras["loop"]
        or "Ale bottle" in a.names
    ):
        raise ValueError("Unexpected bottle or pickup timing")
    tr = tracks_for(a, c)
    data = bytearray(a.data)
    idx = add_prop(d, data, "Ale bottle", bottle(px))
    pos = np.zeros((11, 3))
    hand = "LeftGrasp" if src.stem.startswith("Guard A") else "RightGrasp"
    lower = -37 if src.stem.startswith("Crossbowman") else -35
    rot = Rotation.from_euler(
        "x",
        np.array([-5, -5, -5, -5, -13, -22, -35, -61, -111, lower, lower])[:, None],
        degrees=True,
    ).as_quat()
    size = np.zeros_like(pos)
    for k in range(c.extras["actionDone"], 10):
        if src.stem.startswith("Archer"):
            from archer_draw import palm

            pos[k] = palm(a, tr, k, "Right")
        else:
            pos[k] = world(a, tr, k)[a.names[hand], :3, 3]
        size[k] = 1
    pos[:3] = pos[3]
    for kind, values in (("scale", size), ("translation", pos), ("rotation", rot)):
        append_track(d, data, raw, (idx, kind), validate(values, kind, 10, False))
        if kind == "scale":
            raw["samplers"][-1]["interpolation"] = "STEP"
    save(dest, d, data)
