"""Move RobinTown's feather to the right of his hat and tuck it under the hood."""

import argparse
from pathlib import Path

import numpy as np
from scripts.third_person.actors import Model

from forest_palette import append as append_tint
from prop_normals import append, save

# Vertex loops on the clean town mesh, in face winding order. The first
# surrounds the old socket, the second cuts the quill above the fabric
# and the third seats it on the opposite brim.
CROWN = np.array(
    [
        11432,
        9229,
        33626,
        5059,
        102,
        677,
        32131,
        32133,
        31960,
        22775,
        2325,
        33177,
        32609,
        28314,
        5559,
        19415,
        30663,
        12657,
    ]
)
QUILL = np.array(
    [
        16760,
        86,
        14347,
        16515,
        29807,
        22924,
        939,
        13101,
        22210,
        32246,
        9072,
        24920,
        25662,
        30246,
        31554,
        29663,
    ]
)
BRIM = np.array([35822, 16281, 3548, 22287, 32152, 15395, 2096])
TIP = 422
SEAT = 35456
# Triangulate the concave opening in the felt. A triangle fan would fold
# over itself. The binding strip refers to BRIM followed by QUILL.
CAP = np.array(
    [
        [13, 14, 15],
        [4, 5, 6],
        [11, 12, 13],
        [13, 15, 16],
        [11, 13, 16],
        [11, 16, 17],
        [11, 17, 0],
        [1, 2, 3],
        [1, 3, 4],
        [11, 0, 1],
        [9, 10, 11],
        [9, 11, 1],
        [6, 7, 8],
        [4, 6, 8],
        [4, 8, 9],
        [4, 9, 1],
    ]
)
BINDING = np.array(
    [
        [0, 16, 15],
        [0, 17, 16],
        [0, 1, 17],
        [1, 18, 17],
        [1, 19, 18],
        [1, 20, 19],
        [1, 21, 20],
        [1, 22, 21],
        [1, 7, 22],
        [1, 8, 7],
        [1, 2, 8],
        [2, 3, 8],
        [3, 9, 8],
        [3, 10, 9],
        [3, 11, 10],
        [3, 4, 11],
        [4, 12, 11],
        [4, 13, 12],
        [4, 14, 13],
        [4, 5, 14],
        [5, 15, 14],
        [5, 6, 15],
        [6, 0, 15],
    ]
)
# A quarter turn sweeps the tip back, preserving the original handedness,
# surface normals and tangents of the painted feather.
TURN = np.array([[0, 0, 1], [0, 1, 0], [-1, 0, 0]])
PX = 57.0 / 1.79


def patch(faces, ring):
    """Flood from the feather tip up to the welded seam."""
    vertices = np.zeros(faces.max() + 1, dtype=bool)
    vertices[TIP] = True
    while True:
        active = vertices[faces].any(axis=1)
        if active.sum() > 1200:
            raise ValueError("Broken feather seam")
        count = vertices.sum()
        vertices[faces[active]] = True
        vertices[ring] = False
        if vertices.sum() == count:
            return active


def select(points, faces):
    if points.shape != (36017, 3) or faces.shape != (59504, 3):
        raise ValueError("Expected the clean RobinTown mesh")
    _, first, indices = np.unique(
        points, axis=0, return_index=True, return_inverse=True
    )
    welded = first[indices]
    f = welded[faces]
    crown = patch(f, welded[CROWN])
    plume = patch(f, welded[QUILL])
    brim = (f == welded[SEAT]).any(1)
    if (
        (crown.sum(), plume.sum(), brim.sum()) != (1108, 1018, 7)
        or np.any(plume & ~crown)
        or np.any(crown & brim)
    ):
        raise ValueError("Unexpected hat topology")
    return ~(crown | brim), plume


def normalize(v):
    lengths = np.linalg.norm(v, axis=-1, keepdims=True)
    if np.any(lengths < 1e-10):
        raise ValueError("Degenerate seam")
    return v / lengths


def stitch(attrs, triangles, color):
    """Use a small matching fabric swatch from the town atlas."""
    v = attrs["POSITION"][triangles]
    edge = v[:, 1] - v[:, 0]
    normal = normalize(np.cross(edge, v[:, 2] - v[:, 0]))
    tangent = normalize(edge)
    bitangent = np.cross(normal, tangent)
    attrs["NORMAL"][triangles] = normal[:, None]
    xyz = np.rint(127 * tangent).astype("i1")
    attrs["TANGENT"][triangles, :3] = xyz[:, None]
    attrs["TANGENT"][triangles, 3] = 127
    delta = v - v.mean(1, keepdims=True)
    uv = delta @ np.stack([tangent, bitangent], axis=-1)
    attrs["TEXCOORD_0"][triangles] = (color + 6.0 * uv / np.max(np.abs(uv))) / 4096


def assemble(attrs, faces, head, tip):
    points = attrs["POSITION"]
    body, plume = select(points, faces)
    fixed = np.unique(faces[body])
    red = np.unique(faces[plume])
    if len(np.intersect1d(fixed, red)):
        raise ValueError("Incomplete separation of feather and crown")
    first = len(fixed) + len(red)
    patch_ids = CROWN[CAP].ravel()
    seam = np.r_[BRIM, QUILL][BINDING].ravel()
    gather = np.r_[fixed, red, patch_ids, seam]
    new = {name: rows[gather].copy() for name, rows in attrs.items()}
    tris = np.arange(first, len(gather)).reshape(-1, 3)
    result = np.vstack(
        [
            np.searchsorted(fixed, faces[body]),
            len(fixed) + np.searchsorted(red, faces[plume]),
            tris,
        ]
    ).astype(faces.dtype)
    # The binding and the feather share exact positions even at UV seams.
    moving = np.r_[
        np.zeros(len(fixed), bool),
        np.ones(len(red), bool),
        np.zeros(len(patch_ids), bool),
        (BINDING >= len(BRIM)).ravel(),
    ]
    v = new["POSITION"][moving]
    base = points[QUILL].mean(0)
    anchor = points[SEAT] + np.array([-0.07, 0.53, 0.08]) / PX
    new["POSITION"][moving] = (v - base) @ TURN.T + anchor
    new["NORMAL"][moving] = new["NORMAL"][moving] @ TURN.T
    new["TANGENT"][moving, :3] = new["TANGENT"][moving, :3] @ TURN.T
    stitch(new, tris[: len(CAP)], [3969, 3127])
    stitch(new, tris[len(CAP) :], [1751, 88])
    # The original tuck weights extended into the crown. Pin the new
    # binding to the hat and fold only the upper vanes under the hood.
    affected = moving | (new["JOINTS_0"] == tip).any(1)
    h = (new["POSITION"][affected, 1] - anchor[1]) * PX
    t = np.where(moving[affected], np.clip((h - 0.15) / 2.45, 0, 1), 0)
    new["JOINTS_0"][affected] = 0
    new["WEIGHTS_0"][affected] = 0
    new["JOINTS_0"][affected, :2] = np.c_[
        np.where(t == 1, tip, head), np.where((t > 0) & (t < 1), tip, 0)
    ]
    new["WEIGHTS_0"][affected, :2] = np.c_[
        np.where(t == 1, 1, 1 - t), np.where(t == 1, 0, t)
    ]
    return new, result, moving


def tuck(model, binary, head, tip):
    doc = model.doc
    skin = doc["skins"][0]
    node = skin["joints"][tip]
    origin = np.array(doc["nodes"][node]["translation"])
    inv = model.get(skin["inverseBindMatrices"])[head].reshape(4, 4).T
    old = inv[:3, :3] @ [-3.4, -3.6, 0.0] / PX
    delta = inv[:3, :3] @ [2.65, -4.18, 1.91] / PX
    for clip in doc["animations"]:
        for ch in clip["channels"]:
            if ch["target"] != {"node": node, "path": "translation"}:
                continue
            sampler = clip["samplers"][ch["sampler"]]
            index = sampler["output"]
            values = model.get(index)
            f = (values - origin) @ old / (old @ old)
            if not np.allclose(values, origin + f[:, None] * old, atol=1e-5, rtol=0):
                raise ValueError("Unexpected feather translation")
            sampler["output"] = append(
                doc, binary, index, (origin + f[:, None] * delta).astype("<f4")
            )


def build(src, dst):
    if dst.resolve() == src.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the rigged source intact")
    model = Model(src)
    doc = model.doc
    names = [doc["nodes"][i]["name"] for i in doc["skins"][0]["joints"]]
    if not any(n.get("name") == "Town hood" for n in doc["nodes"]):
        raise ValueError("Expected RobinTown's hood")
    head, tip = names.index("Head"), names.index("head_end")
    pr = doc["meshes"][0]["primitives"][0]
    attrs = pr["attributes"]
    if set(attrs) != {
        "POSITION",
        "NORMAL",
        "TANGENT",
        "TEXCOORD_0",
        "JOINTS_0",
        "WEIGHTS_0",
    }:
        raise ValueError("Expected the textured town rig")
    rows = {k: model.get(i) for k, i in attrs.items() if k != "TANGENT"}
    acc = doc["accessors"][attrs["TANGENT"]]
    if (acc["componentType"], acc["type"], acc["normalized"]) != (5120, "VEC4", True):
        raise ValueError("Expected packed tangents")
    rows["TANGENT"] = np.frombuffer(
        model.view(acc["bufferView"]),
        dtype="i1",
        offset=acc.get("byteOffset", 0),
        count=acc["count"] * 4,
    ).reshape(-1, 4)
    faces = model.get(pr["indices"]).reshape(-1, 3)
    new, result, moving = assemble(rows, faces, head, tip)
    binary = bytearray(model.data)
    for k, i in attrs.items():
        attrs[k] = append(doc, binary, i, new[k])
    pr["indices"] = append(doc, binary, pr["indices"], result.reshape(-1, 1))
    # Keep the character's original on-screen scale after moving the tip.
    doc["asset"].setdefault("extras", {}).setdefault(
        "spriteReferenceHeight", float(np.ptp(rows["POSITION"][:, 1]))
    )
    # Only the feather gets a red accent at sprite resolution.
    gain = np.ones((len(moving), 3))
    gain[moving] = [1.75, 0.625, 0.5625]
    append_tint(doc, binary, pr, gain)
    tuck(model, binary, head, tip)
    save(model, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
