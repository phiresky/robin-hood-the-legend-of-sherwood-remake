"""Audit body and equipment handoffs when a fall, hold or recovery shares a sprite.

Read the last displayed pose, separately from the GLB's closing sample.
Report exact matches of the source frame, including its sprite offset, in every
direction. A prop visibility change is meaningful even if both hands agree.
"""

import argparse
import csv
from collections import defaultdict
from pathlib import Path
from urllib.parse import unquote

import numpy as np
from scipy.spatial.transform import Rotation
from scripts.third_person.actors import Model

from fidelity import embedded_frames
from scale_gallery import cards
from sprite_clock import game_keys
from weapon_audit import scale

# Fall to hold, then from the unconscious pose to the appropriate stand-up.
# A fatal backward fall may end with the legs in a different position.
EDGES = (
    (41, 47),
    (43, 47),
    (105, 106),
    (112, 113),
    (44, 48),
    (46, 48),
    (107, 108),
    (114, 115),
    (48, 49),
    (108, 110),
    (115, 117),
    (44, 45),
    (46, 45),
    (107, 109),
    (114, 116),
)


def endpoints(model, clips):
    """Read the first, last displayed and closing key of every selected clip."""
    size = 3 * len(clips)
    tracks = {}
    for prop, default in (
        ("translation", [0] * 3),
        ("rotation", [0, 0, 0, 1]),
        ("scale", [1] * 3),
    ):
        rest = np.array([n.get(prop, default) for n in model.nodes], dtype=float)
        tracks[prop] = np.broadcast_to(rest, (size, *rest.shape)).copy()
    if any("matrix" in n for n in model.nodes):
        raise ValueError("Expected campaign nodes with position, orientation and scale")
    for j, c in enumerate(clips.values()):
        seen = set()
        indices = {}
        for ch in c["channels"]:
            key = ch["target"]
            i, p = key["node"], key["path"]
            if (i, p) in seen:
                raise ValueError(f"{c['name']}: duplicate {p} on node {i}")
            seen.add((i, p))
            sampler = c["samplers"][ch["sampler"]]
            source = sampler["input"]
            if source not in indices:
                t = model.get(source).ravel()
                indices[source] = (len(t), game_keys(c["extras"], t)[[0, -2, -1]])
            n, rows = indices[source]
            values = model.get(sampler["output"])
            if len(values) != n or sampler.get("interpolation", "LINEAR") not in {
                "LINEAR",
                "STEP",
            }:
                raise ValueError(f"{c['name']}: unsupported sampling")
            tracks[p][3 * j : 3 * j + 3, i] = values[rows]

    world = np.zeros((size, len(model.nodes), 4, 4))
    rotation = Rotation.from_quat(tracks["rotation"].reshape(-1, 4)).as_matrix()
    world[:, :, :3, :3] = (
        rotation.reshape(size, -1, 3, 3) * tracks["scale"][:, :, None, :]
    )
    world[:, :, :3, 3] = tracks["translation"]
    world[:, :, 3, 3] = 1

    def visit(i):
        for child in model.nodes[i].get("children", ()):
            world[:, child] = world[:, i] @ world[:, child]
            visit(child)

    for root in model.doc["scenes"][model.doc.get("scene", 0)]["nodes"]:
        visit(root)
    if not np.all(np.isfinite(world)):
        raise ValueError("Non-finite endpoint")
    return {i: world[3 * j : 3 * j + 3] for j, i in enumerate(clips)}


def originals(assets, bank, clips):
    frames = {}
    for i, c in clips.items():
        dirs = embedded_frames(assets, bank, i)
        if not dirs or any(len(d) != len(c["extras"]["frames"]) for d in dirs):
            raise ValueError(f"{bank}/{i}: inconsistent source timing")
        frames[i] = tuple(tuple(d[k] for d in dirs) for k in (0, -1))
    return frames


def compare(model, a, b, px):
    """Measure all joints in sprite coordinates and each visible prop's surface."""
    nodes = model.nodes
    shift = np.zeros(3)
    origin = [
        i
        for i, n in enumerate(nodes)
        if n.get("extras", {}).get("spriteOrigin") is True
    ]
    if origin:
        if len(origin) != 1 or "mesh" in nodes[origin[0]]:
            raise ValueError("Expected a single empty sprite origin")
        (i,) = origin
        shift = a[i, :3, 3] - b[i, :3, 3]
    change = a[:, :3, 3] - b[:, :3, 3] - shift
    js = model.skin["joints"]
    motion = np.linalg.norm(change[js], axis=-1) * px
    physical = np.linalg.norm(a[js, :3, 3] - b[js, :3, 3], axis=-1) * px
    k = int(motion.argmax())
    gained = []
    lost = []
    worst = 0.0
    item = ""
    for i in model.props:
        name = nodes[i]["name"]
        before, after = (np.max(abs(m[i, :3, :3])) > 1.0e-6 for m in (a, b))
        if before != after:
            (lost if before else gained).append(name)
        elif before:
            dr = a[i, :3, :3] - b[i, :3, :3]
            if not np.any(dr) and not np.any(change[i]):
                continue
            for part in model.doc["meshes"][nodes[i]["mesh"]]["primitives"]:
                vertices = model.get(part["attributes"]["POSITION"])
                d = np.linalg.norm(vertices @ dr.T + change[i], axis=1).max() * px
                if d > worst:
                    worst = float(d)
                    item = name
    return {
        "world_joint_px": round(float(physical.max()), 4),
        "joint_px": round(float(motion[k]), 4),
        "joint": nodes[js[k]]["name"],
        "prop_px": round(worst, 4),
        "prop": item,
        "disappears": " | ".join(sorted(lost)),
        "appears": " | ".join(sorted(gained)),
        "origin_px": round(float(np.linalg.norm(shift) * px), 4),
    }


def inspect(path, assets, banks):
    m = Model(path)
    actions = {c["extras"]["actionId"]: c for c in m.doc["animations"]}
    if len(actions) != len(m.doc["animations"]):
        raise ValueError(f"{path}: duplicate action IDs")
    pairs = [(i, j) for i, j in EDGES if i in actions and j in actions]
    if not pairs:
        return
    clips = {i: actions[i] for i in sorted({i for pair in pairs for i in pair})}
    states = endpoints(m, clips)
    px = scale(m, banks[0])
    jumps = {}
    for i, j in pairs:
        gap = compare(m, states[i][1], states[j][0], px)
        end = (
            gap
            if np.array_equal(states[i][1], states[i][2])
            else compare(m, states[i][2], states[j][0], px)
        )
        jumps[i, j] = {
            **gap,
            **{
                "closing_" + k: v
                for k, v in end.items()
                if k in ("joint_px", "prop_px", "appears", "disappears")
            },
        }
    for bank in banks:
        frames = originals(assets, bank, clips)
        for i, j in pairs:
            yield dict(
                bank=bank,
                model=path.stem,
                source=clips[i]["name"],
                target=clips[j]["name"],
                start=i,
                end=j,
                same=frames[i][1] == frames[j][0],
                **jumps[i, j],
            )


def collect(root, assets, only=()):
    paths = defaultdict(list)
    for card in cards(root):
        if not only or card["name"] in only:
            paths[root / unquote(card["file"])].append(card["name"])
    missing = set(only).difference(name for banks in paths.values() for name in banks)
    if missing:
        raise ValueError(f"No matching characters for {sorted(missing)}")
    for path, banks in paths.items():
        yield from inspect(path, assets, banks)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument(
        "assets", type=Path, help="CastViewer/assets with embedded sprites"
    )
    parser.add_argument("output", type=Path)
    parser.add_argument("--bank", action="append", default=[])
    args = parser.parse_args()
    rows = list(collect(args.root, args.assets, args.bank))
    if not rows:
        raise ValueError("No fall or recovery pairs in the supplied banks")
    with args.output.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    same = [r for r in rows if r["same"]]
    flips = [r for r in same if r["appears"] or r["disappears"]]
    print(
        f"{len(rows)} pairs, {len(same)} same source, {len(flips)} visibility changes"
    )


if __name__ == "__main__":
    main()
