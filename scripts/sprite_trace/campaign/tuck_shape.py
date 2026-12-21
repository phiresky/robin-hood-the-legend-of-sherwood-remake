"""Reshape Friar Tuck's robe on the animated campaign model.

Run from the campaign staging directory with the canonical GLB under models/.
Bake from tuck/ with CAST_DATA set to an absolute path and run
fastbake.py "Friar Tuck" --threads 3 --output banks there.
"""

import argparse
import copy
from pathlib import Path

import numpy as np
from carryfit import save, subset
from merge_poses import read_glb
from scipy.interpolate import PchipInterpolator
from scipy.spatial.transform import Rotation

NAME = "Friar Tuck"

# Normalized bind-pose sections from sole to crown. The rope sits near .55.
# Keep the hood, head, sandals and ankle openings close to their initial sizes.
_HEIGHT = [0, 0.08, 0.125, 0.22, 0.39, 0.55, 0.66, 0.76, 0.86, 0.93, 1]
_WIDTH = PchipInterpolator(
    _HEIGHT, [1, 1, 1.16, 1.31, 1.42, 1.5, 1.48, 1.33, 1.1, 1, 1]
)
_DEPTH = PchipInterpolator(
    _HEIGHT, [1, 1, 1.14, 1.32, 1.56, 1.63, 1.52, 1.35, 1.1, 1, 1]
)


def smooth(x):
    t = np.clip(x, 0, 1)
    return t * t * (3 - 2 * t)


def reshape(v):
    x, y, z = v.T
    sleeve = smooth((abs(x) - 0.16) / 0.12) * smooth((y - 0.35) / 0.11)
    # Carry the bell sleeves out with the ribs. Limit the displacement
    # at the outer edge so the hands remain near the rounded waist.
    dx = x * (_WIDTH(y) - 1) * (1 - sleeve) + 0.093 * np.sign(x) * sleeve
    dz = (z - 0.01) * (_DEPTH(y) - 1) * (1 - sleeve)
    return np.column_stack((x + dx, y, z + dz))


def normalise(v):
    lengths = np.linalg.norm(v, axis=1, keepdims=True)
    if np.any(lengths < 1e-8):
        raise ValueError("Degenerate surface direction")
    return v / lengths


def replace_track(model, data, sampler, keys):
    # Shared clip outputs must remain available to other actions.
    acc = copy.deepcopy(model.a.accessors[sampler.output])
    view = copy.deepcopy(model.a.bufferViews[acc.bufferView])
    view.byteOffset, view.byteLength = len(data), keys.nbytes
    acc.byteOffset, acc.bufferView = 0, len(model.a.bufferViews)
    sampler.output = len(model.a.accessors)
    model.a.bufferViews.append(view)
    model.a.accessors.append(acc)
    data.extend(keys.tobytes())


def relax_walk(model, data, tracks):
    # Lower both elbows toward the rope without changing the forward swing.
    keys = {key: model.get(track.output) for key, track in tracks.items()}
    for side, sign in (("Left", -1), ("Right", 1)):
        sampler = tracks[side + "Arm", "rotation"]
        parent = model.names[side + "Shoulder"]
        values = keys[side + "Arm", "rotation"].copy()
        tilt = Rotation.from_euler("z", sign * 7, degrees=True).as_matrix()
        for k, q in enumerate(values):
            world = model.transforms({key: vals[k] for key, vals in keys.items()})
            basis = world[parent, :3, :3]
            local = Rotation.from_matrix(np.linalg.solve(basis, tilt @ basis))
            turned = (local * Rotation.from_quat(q)).as_quat()
            q[:] = turned if q @ turned >= 0 else -turned
        replace_track(model, data, sampler, values)


def update_tracks(model, data, height):
    """Relax the walking arms and translate the mace with the right palm."""
    bind = model.transforms()
    hand = model.names["RightHand"]
    forearm = model.names["RightForeArm"]
    wrist = bind[hand, :3, 3]
    reach = wrist - bind[forearm, :3, 3]
    grip = wrist / height + 0.028 * reach / np.linalg.norm(reach)
    delta = height * (reshape(grip[None])[0] - grip)
    bone = model.ids.index(hand)
    for clip in model.a.animations:
        tracks = {
            (model.nodes[c.target.node].name, c.target.path): clip.samplers[c.sampler]
            for c in clip.channels
        }
        if clip.name == "WalkingUpright":
            relax_walk(model, data, tracks)
        sampler = tracks.get(("Mace", "translation"))
        if sampler is None:
            continue
        keys = {key: model.get(track.output) for key, track in tracks.items()}
        positions = keys["Mace", "translation"].copy()
        for k, point in enumerate(positions):
            if np.any(keys["Mace", "scale"][k]):
                world = model.transforms({key: vals[k] for key, vals in keys.items()})
                point += (world[hand] @ model.inv[bone])[:3, :3] @ delta
        replace_track(model, data, sampler, positions)


def build(path, output):
    if path.resolve() == output.resolve():
        raise ValueError("Choose a separate output directory")
    # Match the accessory tracks without decoding every unrelated animation.
    meta, _ = read_glb(path)
    mace = next(i for i, node in enumerate(meta["nodes"]) if node.get("name") == "Mace")
    equipped = tuple(
        clip["name"]
        for clip in meta["animations"]
        if any(c["target"]["node"] == mace for c in clip["channels"])
    )
    if not equipped:
        raise ValueError("Expected animated mace tracks")
    model, doc = subset(path, equipped + ("WalkingUpright",))
    if not any(a.name == "WalkingUpright" for a in model.a.animations):
        raise ValueError("Missing walking animation")
    attrs = model.a.meshes[0].primitives[0].attributes
    data = bytearray(model.data)

    def store(index, array):
        acc = doc["accessors"][index]
        view = doc["bufferViews"][acc["bufferView"]]
        start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
        values = np.asarray(array, dtype="<f4")
        if values.shape != model.get(index).shape or not np.isfinite(values).all():
            raise ValueError("Invalid attribute data")
        data[start : start + values.nbytes] = values.tobytes()
        if "min" in acc or "max" in acc:
            acc.update(min=values.min(axis=0).tolist(), max=values.max(axis=0).tolist())

    height = np.ptp(model.v[:, 1])
    v = model.v.astype(float) / height
    store(attrs.POSITION, reshape(v) * height)
    # Use the local deformation gradient to keep the smooth normals and UV
    # tangents continuous at texture seams, including along the knotted belt.
    step = 1e-5
    gradient = np.stack(
        [(reshape(v + d) - reshape(v - d)) / (2 * step) for d in np.eye(3) * step],
        axis=2,
    )
    if np.min(np.linalg.det(gradient)) <= 0:
        raise ValueError("Robe deformation folds over")
    normals = model.get(attrs.NORMAL)
    store(
        attrs.NORMAL,
        normalise(
            np.linalg.solve(gradient.transpose(0, 2, 1), normals[..., None])[..., 0]
        ),
    )
    tangent = model.get(attrs.TANGENT).copy()
    tangent[:, :3] = normalise(np.einsum("nij,nj->ni", gradient, tangent[:, :3]))
    store(attrs.TANGENT, tangent)
    update_tracks(model, data, height)
    output.parent.mkdir(exist_ok=True, parents=True)
    save(output, model, doc, data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", type=Path, default=Path("models"))
    parser.add_argument("--out", type=Path, default=Path("tuck"))
    args = parser.parse_args()
    build(args.models / (NAME + ".glb"), args.out / "models" / (NAME + ".glb"))
