"""Join the stowed mace to Tuck’s rope belt with a leather keeper and strap."""

import numpy as np
from scipy.spatial.transform import Rotation

from hood_fit import add_prop
from soldier_restore_arms import norm, unit
from tuck_restore import write_track
from tuck_restore_posture import px

ROPE_VERTEX = 12295
KEEPER = 6.12


def leather(p, ring):
    import trimesh

    base = (98, 55, 28)
    edge = (135, 81, 44)
    stitch = (178, 128, 73)
    brass = (206, 168, 91)
    parts = []

    def add(mesh, tint, delta):
        mesh.apply_translation(delta)
        parts.append((mesh, tint))

    if ring:
        for dy, width, radius, tint in [
            (0, 1.14, 0.795, base),
            (-0.49, 0.12, 0.82, edge),
            (0.49, 0.12, 0.82, edge),
        ]:
            hoop = trimesh.creation.annulus(
                r_min=0.565, r_max=radius, height=width, sections=24
            )
            hoop.vertices = (
                hoop.vertices
                @ Rotation.from_euler("x", -90, degrees=True).as_matrix().T
            )
            add(hoop, tint, (0, KEEPER + dy, 0))
        cap = trimesh.creation.icosphere(subdivisions=1, radius=0.205)
        cap.vertices[:, 2] *= 0.48
        add(cap, brass, (0, KEEPER, 0.795))
    else:

        def block(x, y, z, dx, dy, dz, tint):
            add(trimesh.creation.box(extents=(dx, dy, dz)), tint, (x, y, z))

        block(0, 0.5, 0, 1.08, 1.03, 0.168, base)
        for side in (-1, 1):
            block(0.505 * side, 0.5, 0, 0.088, 1.02, 0.185, edge)
            for y in np.linspace(0.075, 0.925, 8):
                block(0.39 * side, y, 0.085, 0.044, 0.061, 0.018, stitch)
        block(0, 0.94, 0, 1.28, 0.118, 0.24, edge)
        rivet = trimesh.creation.icosphere(subdivisions=1, radius=0.175)
        rivet.vertices[:, 1] *= 0.16
        rivet.vertices[:, 2] *= 0.45
        add(rivet, brass, (0, 0.94, 0.13))
    mesh = trimesh.util.concatenate([m for m, c in parts])
    rgb = np.vstack([np.tile(c, (len(m.vertices), 1)) for m, c in parts])
    return mesh.vertices / p, mesh.vertex_normals, (rgb / 255.0) ** 2.2, mesh.faces


def belt_point(a, w):
    """Skin the point on the visible rope, including its spine influences."""
    j = a.j[ROPE_VERTEX]
    nodes = np.asarray(a.ids)[j]
    bone = w[:, nodes] @ a.inv[j]
    return np.einsum(
        "nkij,k,j->ni", bone[:, :, :3], a.w[ROPE_VERTEX], a.coords[ROPE_VERTEX]
    ) * px(a)


def strap_pose(anchor, G, Rb):
    """Set the strap's upper end on the rope with its bottom fixed to the keeper."""
    start = np.array([0.0, KEEPER, -0.66])
    end = ((anchor - G)[:, None] @ Rb)[:, 0]
    segment = end - start
    up = unit(segment)
    fwd = unit(np.cross(np.array([1.0, 0.0, 0.0]), up))
    if (norm(fwd) < 0.999).any():
        raise ValueError("Degenerate sling orientation")
    side = np.cross(up, fwd)
    basis = np.stack([side, up, fwd], 2)
    scale = np.ones_like(segment)
    scale[:, 1] = norm(segment)
    return start, Rotation.from_matrix(basis).as_quat(), scale


def sling(a, d, b, idx, w, spans, active, G, Rb):
    """Make both pieces inherit the rigid mace transform and its visibility."""
    p = px(a)
    d["materials"].append(
        {
            "name": "Chestnut sling",
            "doubleSided": True,
            "pbrMetallicRoughness": {"metallicFactor": 0.08, "roughnessFactor": 0.76},
        }
    )
    nodes = d["nodes"]
    children = []
    for name in ["Mace keeper", "Belt sling"]:
        child = add_prop(d, b, name, leather(p, not children))
        d["scenes"][d.get("scene", 0)]["nodes"].remove(child)
        nodes[child].pop("scale")
        children.append(child)
    nodes[idx]["children"] = children
    strap = children[-1]
    start, quat, scale = strap_pose(belt_point(a, w), G, Rb)
    nodes[strap]["translation"] = (start / p).tolist()
    write_track(d, b, strap, "rotation", quat, spans, act=active)
    write_track(d, b, strap, "scale", scale, spans, act=active)
