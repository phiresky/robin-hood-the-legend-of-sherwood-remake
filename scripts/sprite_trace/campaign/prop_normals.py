"""Separate flat end caps from round equipment without moving any triangles.

A cap and a cylindrical side meet at a hard corner. A shared vertex there
tilts the lighting along the shaft, leaving long streaks or a sequence of
dark bands on a segmented bow. Keep the existing side vertices, and give
each cap its own copy of the rim with a flat normal.
"""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scripts.third_person.actors import Model

from cast_export import pack
from merge_poses import write_glb


def components(count, faces):
    """Yield the face rows and local indices of each connected solid."""
    if faces.min() < 0 or faces.max() >= count:
        raise ValueError("Invalid equipment triangle")
    edges = faces.ravel(), faces[:, [1, 2, 0]].ravel()
    graph = coo_matrix((np.ones(faces.size, dtype="u1"), edges), shape=(count, count))
    _, labels = connected_components(graph, directed=False)
    groups = labels[faces[:, 0]]
    for label in np.unique(groups):
        rows = np.flatnonzero(groups == label)
        if len(rows) < 24 or len(rows) % 4:
            continue
        indices, inverse = np.unique(faces[rows].ravel(), return_inverse=True)
        yield rows, indices, inverse.reshape(-1, 3)


def cylinder(points, faces):
    """Recognize closed round rods with two triangulated fans and one side strip."""
    n = len(faces) // 4
    if n < 6 or len(points) != 2 * n + 2 or len(faces) != 4 * n:
        return None
    degree = np.bincount(faces.ravel(), minlength=len(points))
    centers = np.flatnonzero(degree == n)
    ring = np.flatnonzero(degree == 5)
    if len(centers) != 2 or len(ring) != 2 * n:
        return None
    start, end = points[centers]
    axis = end - start
    length = np.linalg.norm(axis)
    if length <= 1e-8:
        return None
    axis /= length
    offset = points - start
    height = offset @ axis
    top = height > length * 0.5
    radial = offset - np.outer(height, axis)
    radius = np.linalg.norm(radial[ring], axis=1)
    if radius.min() <= 1e-8 or not np.allclose(radius, radius.mean(), rtol=2e-4):
        return None
    if not np.allclose(height, top * length, rtol=0, atol=radius.mean() * 2e-4):
        return None
    caps = np.any(np.isin(faces, centers), axis=1)
    # Reject tapered limbs, reversed faces, unrelated solids and previously
    # split rims. Only cap triangles should lie in an end plane.
    if not np.array_equal(caps, np.ptp(top[faces].astype(int), axis=1) == 0):
        return None
    a, b, c = points[faces].transpose(1, 0, 2)
    normals = np.cross(b - a, c - a)
    cap_normal = np.where(top[:, None], axis, -axis)
    if np.any((normals[caps] * cap_normal[faces[caps, 0]]).sum(1) <= 0):
        return None
    if np.any((normals[~caps] * radial[faces[~caps, 0]]).sum(1) <= 0):
        return None
    if len(np.unique(faces[caps])) != len(points) or caps.sum() != 2 * n:
        return None
    side = cap_normal.copy()
    side[ring] = radial[ring] / radius[:, None]
    return ring, caps, side, cap_normal[ring]


def split(points, normals, faces):
    """Return a vertex gather, corrected normals, triangle indices and rod count."""
    gather = [np.arange(len(points))]
    normal = [normals.copy()]
    new_faces = faces.astype(np.int64)
    size = len(points)
    for rows, ids, local in components(len(points), faces):
        rod = cylinder(points[ids].astype(float), local)
        if rod is None:
            continue
        ring, caps, side, flat = rod
        normal[0][ids] = side
        copies = ids.copy()
        copies[ring] = size + np.arange(len(ring))
        new_faces[rows[caps]] = copies[local[caps]]
        gather.append(ids[ring])
        normal.append(flat.astype(normals.dtype))
        size += len(ring)
    return np.concatenate(gather), np.vstack(normal), new_faces, len(gather) - 1


def rigid(model):
    """Visit each rigid mesh once, leaving the skin and textured props intact."""
    seen = set()
    for i in model.props:
        node = model.nodes[i]
        key = node["mesh"]
        if key in seen:
            continue
        seen.add(key)
        for part in model.doc["meshes"][key]["primitives"]:
            attrs = part["attributes"]
            if (
                part.get("mode", 4) != 4
                or "indices" not in part
                or part.get("targets")
                or not {"POSITION", "NORMAL", "COLOR_0"} <= attrs.keys()
                or attrs.keys() - {"POSITION", "NORMAL", "COLOR_0", "_SPRITE_TINT"}
            ):
                continue
            points = model.get(attrs["POSITION"])
            normal = model.get(attrs["NORMAL"])
            if normal.dtype != np.dtype("<f4"):
                continue
            faces = model.get(part["indices"]).reshape(-1, 3)
            result = split(points, normal, faces)
            if result[-1]:
                yield node["name"], part, result


def append(doc, binary, src, data):
    accessor = doc["accessors"][src].copy()
    old = doc["bufferViews"][accessor["bufferView"]]
    binary.extend(b"\0" * (-len(binary) % 4))
    view = dict(old, byteOffset=len(binary), byteLength=data.nbytes)
    binary.extend(data.tobytes())
    accessor.update(bufferView=len(doc["bufferViews"]), byteOffset=0, count=len(data))
    if "min" in accessor or "max" in accessor:
        accessor.update(min=data.min(axis=0).tolist(), max=data.max(axis=0).tolist())
    doc["bufferViews"].append(view)
    doc["accessors"].append(accessor)
    return len(doc["accessors"]) - 1


def apply_split(model, binary, name, part, result):
    """Update all corner attributes together, keeping the index width."""
    doc = model.doc
    gather, normal, faces, _ = result
    attrs = part["attributes"]
    for key, index in attrs.items():
        data = normal if key == "NORMAL" else model.get(index)[gather]
        attrs[key] = append(doc, binary, index, data)
    source = part["indices"]
    dtype = model.get(source).dtype
    if faces.max() >= np.iinfo(dtype).max:
        raise ValueError(f"{name} needs a wider index type")
    part["indices"] = append(doc, binary, source, faces.reshape(-1, 1).astype(dtype))


def save(model, binary, dst):
    """Repack referenced accessors before replacing the destination."""
    model.data = memoryview(binary)
    doc, data = pack(model)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        candidate = Path(tmp) / dst.name
        write_glb(candidate, doc, data)
        candidate.replace(dst)


def build(src, dst=None):
    if dst is not None and (
        dst.resolve() == src.resolve() or (dst.exists() and dst.samefile(src))
    ):
        raise ValueError("Keep the input rig intact")
    model = Model(src)
    binary = None
    counts = {}
    for name, part, result in rigid(model):
        count = result[-1]
        counts[name] = counts.get(name, 0) + count
        if dst is None:
            continue
        if binary is None:
            binary = bytearray(model.data)
        apply_split(model, binary, name, part, result)
    if dst is not None:
        if binary is None:
            raise ValueError("No matching equipment on this rig")
        save(model, binary, dst)
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument(
        "dst", type=Path, nargs="?", help="Omit to report counts without writing a file"
    )
    print(build(**vars(parser.parse_args())))
