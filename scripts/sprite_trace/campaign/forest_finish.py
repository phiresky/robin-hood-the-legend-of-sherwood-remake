"""Recover forest Robin's texture and resize his skinned quiver."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from carryfit import subset
from halberd import prop_scale
from repair_cast import save
from town_color import fit_texture

FOCUS = [
    "TransitionWaitingUprightClimbingWallUp",
    "Rolling",
    "TransitionClimbingWallDownWaitingUpright",
    "WaitingSword",
    "StrikingRightSword",
]


def reshape(vertices, normals, px):
    """Thin the case across its principal axis while retaining arrow length."""
    center = vertices.mean(0)
    axis = np.linalg.svd(vertices - center, full_matrices=False)[2][0]
    transform = 0.47 * np.eye(3) + 0.44 * np.outer(axis, axis)
    target = (
        (vertices - center) @ transform
        + center
        + np.array([0.3, -0.9, 0.75]) / round(float(px), 6)
    )
    n = normals @ np.linalg.inv(transform)
    return target, n / np.linalg.norm(n, axis=1, keepdims=True).clip(min=1e-8)


def equipment_colors(actor):
    """Keep drawn string thickness while reducing its bright, dotted edges."""
    for name in ("Bow", "Top string", "Bottom string"):
        mesh = actor.nodes[actor.names[name]].mesh
        (primitive,) = actor.a.meshes[mesh].primitives
        index = primitive.attributes.COLOR_0
        colors = actor.get(index).copy()
        colors[:, :3] *= np.array([0.63, 0.60, 0.55]) if name == "Bow" else 0.10
        yield index, colors


def resize(src, dst):
    a, d = subset(src, ("WaitingUpright",))
    (p,) = [
        prim["attributes"]
        for prim in d["meshes"][0]["primitives"]
        if d["materials"][prim["material"]]["name"] == "Quiver and arrows"
    ]
    data = bytearray(a.data)
    indices = p["POSITION"], p["NORMAL"]
    target = reshape(*(a.get(i) for i in indices), prop_scale(a, src.stem))
    for i, values in [*zip(indices, target, strict=True), *equipment_colors(a)]:
        acc = d["accessors"][i]
        view = d["bufferViews"][acc["bufferView"]]
        if (
            acc["componentType"] != 5126
            or acc["type"] != "VEC3"
            or view.get("byteStride", 12) != 12
            or "sparse" in acc
        ):
            raise ValueError("Expected packed float equipment vectors")
        start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
        v = values.astype("<f4")
        data[start : start + v.nbytes] = v.tobytes()
        if "min" in acc or "max" in acc:
            acc.update(min=v.min(0).tolist(), max=v.max(0).tolist())
    save(dst, d, data)


def refine(src, dst, prior, scores):
    if (
        src.name != "RobinHood.glb"
        or src.resolve() == dst.resolve()
        or (dst.exists() and dst.samefile(src))
    ):
        raise ValueError("Provide RobinHood.glb and a separate output")
    dst.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        colored = Path(tmp) / src.name
        fit_texture(src, colored, prior, scores, FOCUS, 4)
        resize(colored, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    parser.add_argument("--prior", type=Path, default=Path("../inverse"))
    parser.add_argument("--scores", type=Path)
    args = parser.parse_args()
    refine(
        args.src, args.dst, args.prior, args.scores or args.src.parent / "scores.npz"
    )
