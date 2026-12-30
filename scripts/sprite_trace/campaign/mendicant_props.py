"""Add the Mendicant's straw mat and animated coin pouch to a campaign GLB."""

import argparse
from pathlib import Path

import numpy as np
import trimesh
from scipy.spatial.transform import Rotation

from armfit import arm_pose
from batches import height
from carryfit import subset
from repair_cast import append_track, save, tracks_for, validate

# Centers of the ochre cluster triangulated from 12–14 views at sprite scale.
# The opening pose has an empty palm. The first transition key still holds
# the bag before the hand moves inwards to put it away.
RECEIVE = [
    None,
    (6.7, 14.5, 22.1),
    (6.4, 14.2, 19.3),
    (6.1, 14.0, 17.3),
    (6.1, 12.9, 14.8),
    (6.4, 13.3, 14.6),
]
PURSE = {
    "ReceivingPurse": RECEIVE,
    "WaitingWithPurse": [RECEIVE[-1]],
    "TransitionWaitingWithPurseWaitingUpright": [RECEIVE[-2], None, None, None, None],
}


def _rod(start, end, radius, sides=6):
    return trimesh.creation.cylinder(
        radius=radius, segment=[start, end], sections=sides
    )


def _mat():
    # Projecting the outer straw pixels onto the floor puts the sides at
    # ±12 pixels, with the back at -7 and front at +20 along the facing axis.
    rng = np.random.default_rng(7441)
    straw = np.array([0.78, 0.5, 0.075])
    backing = trimesh.creation.box(extents=[23.5, 0.28, 26.4])
    backing.apply_translation([0, 0.14, 6.5])
    yield backing, straw * 0.73
    for x in np.linspace(-11.65, 11.65, 52):
        y = rng.uniform(0.26, 0.4)
        stalk = _rod(
            [x, y, rng.uniform(-7.3, -6.8)],
            [x + rng.uniform(-0.12, 0.12), y, rng.uniform(19.8, 20.5)],
            0.24,
        )
        yield stalk, np.minimum(1, straw * rng.uniform(0.72, 1.3))
    for z in np.linspace(-6.25, 19.25, 15):
        for section in range(8):
            start = -12 + 3 * section
            yield (
                _rod([start, 0.56, z], [start + 3, 0.56, z], 0.13),
                straw * rng.uniform(0.48, 1.0),
            )
    # Frayed ends break up the rectangular silhouette.
    for _ in range(95):
        x, z = rng.uniform([-11.9, -6.8], [11.9, 19.8])
        end = [
            np.clip(x + rng.normal(), -12.4, 12.4),
            0.79,
            np.clip(z + rng.normal() * 3, -7.7, 20.65),
        ]
        yield (
            _rod([x, 0.66, z], end, 0.07, 4),
            np.minimum(1, straw * rng.uniform(0.65, 1.5)),
        )


def _purse():
    bag = trimesh.creation.icosphere(subdivisions=2)
    bag.apply_scale([1.62, 1.55, 1.36])
    yield bag, [0.58, 0.22, 0.036]
    yield _rod([0, 0.88, 0], [0, 1.85, 0], 0.70, 12), [0.47, 0.14, 0.026]
    rim = trimesh.creation.cone(radius=1.0, height=1.15, sections=12)
    rim.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [1, 0, 0]))
    rim.apply_translation([0, 2.4, 0])
    yield rim, [0.69, 0.32, 0.052]
    yield _rod([0, 1.24, 0], [0, 1.49, 0], 0.86, 12), [0.16, 0.06, 0.02]
    for x in (-0.68, 0.64):
        yield _rod([0, 1.39, 0.8], [x, 0.25, 1.4], 0.11), [0.91, 0.54, 0.11]


def append_mesh(doc, binary, name, parts, zoom):
    """Append a rigid prop with a single tint or vertex colors for each part."""

    def acc(values, indices=False, position=False):
        data = np.ascontiguousarray(values, dtype="<u4" if indices else "<f4")
        binary.extend(bytes(-len(binary) % 4))
        item = {
            "bufferView": len(doc["bufferViews"]),
            "count": len(data),
            "componentType": 5125 if indices else 5126,
            "type": "SCALAR" if indices else "VEC3",
        }
        if position:
            item.update(min=data.min(0).tolist(), max=data.max(0).tolist())
        doc["bufferViews"].append(
            {
                "buffer": 0,
                "byteOffset": len(binary),
                "byteLength": data.nbytes,
                "target": 34963 if indices else 34962,
            }
        )
        doc["accessors"].append(item)
        binary.extend(data.tobytes())
        return len(doc["accessors"]) - 1

    meshes, colors = zip(*parts)
    combined = trimesh.util.concatenate(meshes)
    rgb = np.vstack(
        [
            np.broadcast_to(c, (len(m.vertices), 3))
            for m, c in zip(meshes, colors, strict=True)
        ]
    )
    attributes = {
        "POSITION": acc(combined.vertices / zoom, position=True),
        "COLOR_0": acc(rgb),
        "NORMAL": acc(combined.vertex_normals),
    }
    primitive = {
        "attributes": attributes,
        "indices": acc(combined.faces.ravel(), indices=True),
        "material": len(doc["materials"]),
    }
    doc["materials"].append(
        {
            "name": name,
            "pbrMetallicRoughness": {"metallicFactor": 0, "roughnessFactor": 0.92},
        }
    )
    doc["meshes"].append({"name": name, "primitives": [primitive]})
    index = len(doc["nodes"])
    doc["nodes"].append({"name": name, "mesh": len(doc["meshes"]) - 1})
    doc["scenes"][doc.get("scene", 0)]["nodes"].append(index)
    return index


def add_props(src, out):
    """Read an unadorned Mendicant GLB and write a separate equipped model."""
    src, out = Path(src), Path(out)
    if src.resolve() == out.resolve():
        raise ValueError("Keep the source GLB intact")
    actor, doc = subset(src, ("",))
    if not set(PURSE).issubset(c.name for c in actor.a.animations):
        raise ValueError("Expected Mendicant purse clips")
    if {"StrawMat", "Purse"}.intersection(actor.names):
        raise ValueError("Model already has props")
    bind = actor.transforms()
    h = np.ptp(actor.skin(bind)[:, 1])
    zoom = height("Mendicant") / h
    binary = bytearray(actor.data)
    append_mesh(doc, binary, "StrawMat", _mat(), zoom)
    purse = append_mesh(doc, binary, "Purse", _purse(), zoom)
    doc["nodes"][purse]["scale"] = [0.0, 0.0, 0.0]
    for clip, raw in zip(actor.a.animations, doc["animations"], strict=True):
        n = len(clip.extras["frames"])
        path = PURSE.get(clip.name, [None] * n)
        if len(path) != n:
            raise ValueError(f"Unexpected frame count for {clip.name}")
        tracks = {key: v.copy() for key, v in tracks_for(actor, clip).items()}
        scales = np.zeros((n + 1, 3))
        centers = np.zeros_like(scales)
        adjusted = set()
        for k, point in enumerate(path):
            pose = {key: v[k] for key, v in tracks.items()}
            # Ground the seated actor on the mat before fitting the hand. A
            # body-only silhouette fit can mistakenly place feet below it.
            world = actor.transforms(pose)
            floor = actor.skin(world)[:, 1].min()
            basis = world[actor.names["Armature"], :3, :3]
            tracks["Hips", "translation"][k] += np.linalg.solve(
                basis, [0, 0.55 / zoom - floor, 0]
            )
            adjusted.add(("Hips", "translation"))
            # The mat changes the silhouette. Anchor the torso independently
            # of its former floor estimate. He sits up to show his face.
            sit_up = 0.0
            if clip.name == "BeggarShowingFace":
                sit_up = [0, 0.15, 0.4, 0.7, 0.92, 1, 1, 1, 0.92, 0.72, 0.35, 0][k]
            world = actor.transforms(pose)
            spine = actor.names["Spine"]
            head = actor.names["Head"]
            offset = world[head, :3, 3] - world[spine, :3, 3]
            pull_back = 0.0
            if point is not None:
                pull_back = np.clip((22.1 - point[2]) / 7.5, 0, 1)
            elif clip.name == "TransitionWaitingWithPurseWaitingUpright":
                pull_back = (1, 0.9, 0.7, 0.35, 0)[k]
            bend = np.deg2rad(53 - 19 * sit_up - 9 * pull_back) - np.arctan2(
                offset[2], offset[1]
            )
            basis = world[actor.names["Hips"], :3, :3]
            tilt = Rotation.from_rotvec([bend, 0, 0]).as_matrix()
            key = "Spine", "rotation"
            tracks[key][k] = Rotation.from_matrix(
                np.linalg.solve(basis, tilt @ basis)
                @ Rotation.from_quat(pose[key]).as_matrix()
            ).as_quat()
            adjusted.add(key)
            world = actor.transforms(pose)
            palm = np.array([6.7, 13, 22]) + sit_up * np.array([-1, 6, -11])
            if point is not None:
                palm = np.array(point) - [0, 1.2, 0.25]
            elif clip.name == "TransitionWaitingWithPurseWaitingUpright":
                palm = np.array([palm, [4, 10, 12], [3, 9, 10], [5, 11, 15], palm][k])
            for side, sign, target in (
                ("Left", 1, palm),
                ("Right", -1, np.array([-4, 6, 14])),
            ):
                arm = arm_pose(
                    actor,
                    world,
                    bind,
                    h,
                    side,
                    target / zoom,
                    np.array([sign * 0.68, -1, -0.28]),
                )
                for (bone, kind), matrix in arm.items():
                    key = actor.nodes[bone].name, kind
                    adjusted.add(key)
                    tracks[key][k] = Rotation.from_matrix(matrix).as_quat()
            if point is None:
                continue
            m = actor.transforms(pose)
            wrist, elbow = [
                m[actor.names[j], :3, 3] for j in ("LeftHand", "LeftForeArm")
            ]
            centers[k] = (
                wrist + (wrist - elbow) * 0.27 + np.array([0, 1.2, 0.25]) / zoom
            )
            scales[k] = 1
        # Hold the translation while hidden so interpolation never drags a
        # shrinking bag across the scene.
        active = np.flatnonzero(scales[:n, 0])
        if len(active):
            centers[: active[0]] = centers[active[0]]
            centers[active[-1] + 1 :] = centers[active[-1]]
        tracks["Purse", "scale"] = scales
        tracks["Purse", "translation"] = centers
        adjusted.update([("Purse", "scale"), ("Purse", "translation")])
        for name, kind in sorted(adjusted):
            values = validate(tracks[name, kind], kind, n, clip.extras["loop"])
            node = purse if name == "Purse" else actor.names[name]
            append_track(doc, binary, raw, (node, kind), values)
    save(out, doc, binary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    add_props(args.src, args.out)
