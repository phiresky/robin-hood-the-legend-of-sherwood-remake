"""Show only the part of Robin's arrow that has emerged from the quiver.

The quiver has a closed mouth. During pickup the visible shaft runs from
the fingers to this surface. Keep the point inside until the last part of
the draw, then extend the point without changing the nock's world position.
"""

from copy import deepcopy

import numpy as np
from scipy.spatial.transform import Rotation

from forest_fingers import replace
from guard_restore_ik import exp, turn, unit
from sling_clearance import prop

ARROW = "ExtractionArrow"
POINT = "Arrow point"
NOCK = "Arrow nock"
LENGTH = 0.815
SHAFT = 0.505
TIP = 0.035
RADIAL = 0.70


def point_faces(positions, faces):
    """Select the separate connected component at the pointed end."""
    y = positions[:, 1]
    selected = np.isclose(y, 0.0)
    while True:
        touch = selected[faces].any(axis=1)
        if selected[faces[touch]].all():
            break
        selected[faces[touch]] = True
    if (
        not selected.any()
        or selected.all()
        or not np.isclose(y[~selected].min(), -SHAFT - TIP)
        or not np.isclose(y[~selected].max(), -TIP)
        or not -0.05 < y[selected].min() < -TIP
        or y.max() > 1e-6
    ):
        raise ValueError("Unexpected arrow geometry at the point or nock")
    return touch


def piece(actor, doc, binary, primitive, faces):
    """Keep the original materials, vertex colors and winding on both pieces."""
    vertices, local = np.unique(faces.ravel(), return_inverse=True)
    part = deepcopy(primitive)
    part["indices"] = replace(
        actor, doc, binary, primitive["indices"], local.reshape(-1, 1), duplicate=True
    )
    for key, index in primitive["attributes"].items():
        part["attributes"][key] = replace(
            actor, doc, binary, index, actor.get(index)[vertices], duplicate=True
        )
    return part


def split(actor, doc, binary):
    """Keep the intact arrow at rest in all clips without a point track."""
    if any(n.get("name") in {POINT, NOCK} for n in doc["nodes"]):
        raise ValueError("The arrow is already articulated")
    parent = doc["nodes"][actor.names[ARROW]]
    base = doc["meshes"][parent["mesh"]]
    (source,) = base["primitives"]
    faces = actor.get(source["indices"]).reshape(-1, 3)
    at = actor.get(source["attributes"]["POSITION"])
    head = point_faces(at, faces)
    wood = piece(actor, doc, binary, source, faces[~head])
    point = piece(actor, doc, binary, source, faces[head])
    base["primitives"] = [wood]
    index = len(doc["nodes"])
    parent.setdefault("children", []).append(index)
    doc["nodes"].append({"name": POINT, "mesh": len(doc["meshes"])})
    doc["meshes"].append({"name": POINT, "primitives": [point]})
    shaft = actor.names[ARROW]
    roots = [s["nodes"] for s in doc["scenes"] if shaft in s["nodes"]]
    if not roots:
        raise ValueError("Expected the arrow at scene level")
    pivot = len(doc["nodes"])
    for nodes in roots:
        nodes[nodes.index(shaft)] = pivot
    doc["nodes"].append({"name": NOCK, "children": [shaft]})
    return {POINT: index, NOCK: pivot}


def rotation(direction, up, anchor):
    """Transport the nocked orientation back to the quiver without roll.

    Using the bow as an up vector during pickup is singular when the arrow
    passes parallel to it. Only use that constraint after the two meet.
    """
    x = unit(np.cross(direction, up))
    if np.any(np.linalg.norm(x[anchor:], axis=1) < 0.99):
        raise ValueError("Nocked arrow is parallel to the bow")
    if anchor:
        steps = exp(turn(direction[1 : anchor + 1], direction[:anchor]))
        for i in reversed(range(anchor)):
            x[i] = steps[i] @ x[i + 1]
    return Rotation.from_matrix(
        np.stack((x, direction, np.cross(x, direction)), axis=2)
    )


def pivot(tracks):
    """Rotate about the fingers during glTF interpolation, including between keys."""
    result = tracks.copy()
    rotation = tracks[ARROW, "rotation"]
    axis = Rotation.from_quat(rotation).as_matrix()[:, :, 1]
    reach = (SHAFT + TIP) * tracks[ARROW, "scale"][:, 1:2]
    result[NOCK, "translation"] = tracks[ARROW, "translation"] - axis * reach
    result[NOCK, "rotation"] = rotation
    result[ARROW, "translation"] = reach * [0.0, 1.0, 0.0]
    result[ARROW, "rotation"] = np.tile([0.0, 0.0, 0.0, 1.0], (len(axis), 1))
    return result


def emergence(length, extension):
    """Scale around the shaft joint, keeping the visible length in metres."""
    length, extension = np.broadcast_arrays(length, extension)
    if np.any((extension < 0) | (extension > 1) | (length < 0)):
        raise ValueError("Invalid exposed length or arrow point extension")
    stretch = length / (SHAFT + TIP * extension)
    shift = -TIP * (1.0 - extension)
    return stretch, shift


def geometry(actor, world, px):
    """Include the visible arrowhead in surface intersection tests."""
    wood, faces = prop(actor, world, ARROW, px)
    if POINT not in actor.names:
        return wood, faces
    point, head = prop(actor, world, POINT, px)
    if not world[actor.names[POINT], :3, :3].any():
        return wood, faces
    return np.vstack((wood, point)), np.vstack(
        (faces, head.astype(np.int64) + len(wood))
    )
