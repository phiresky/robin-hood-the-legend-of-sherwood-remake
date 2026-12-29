"""Adapt restored Soldier A and Soldier B smooth banks to the traced grips.

Run restore_body.py on the shared playback GLB first, keeping the articulated
finger joints. Run this tool from output/cast on the resulting Soldier A.glb
or Soldier B.glb with a separate output directory and the same base name.
The output retains the six uniform variants, body geometry and equipment tracks.
"""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import torch
from scipy.spatial.transform import Rotation

from batches import height, reference_height
from carryfit import subset
from hand_intersections import HandSurfaces
from repair_cast import append_track, save, tracks_for
from soldier_restore_arms import fit
from soldier_restore_skin import cuff, mesh, optimize, smoothstep
from stock_playback import sample_tracks, world_matrices


def slot(a, doc, index, array):
    """Check the contiguous, independent view before replacing a skin attribute."""
    acc = doc["accessors"][index]
    view = doc["bufferViews"][acc["bufferView"]]
    old = a.get(index)
    if (
        array.dtype != old.dtype
        or array.shape != old.shape
        or not np.isfinite(array).all()
        or view["byteLength"] != array.nbytes
        or view.get("byteStride")
        or acc.get("byteOffset", 0)
    ):
        raise ValueError(f"Unexpected layout for skin accessor {index}")
    return view.get("byteOffset", 0)


def influences(joint_ids, w, forearm):
    """Keep up to three hand influences plus the forearm at the wrist."""
    packed = np.column_stack([w * (1 - forearm[:, None]), forearm])
    top = np.argsort(-packed, axis=1)[:, :4]
    assigned = np.take_along_axis(packed, top, axis=1)
    if not np.allclose(assigned.sum(1), 1) or np.any(assigned < 0):
        raise ValueError("Invalid hand weights or more than four active joints")
    return np.where(assigned > 0, joint_ids[top], 0), assigned


def animate(a, doc, binary, side, old, helper, thumb, axis, move, angles):
    for c, clip in zip(a.a.animations, doc["animations"], strict=True):
        tracks = tracks_for(a, c)
        keys = [(side + "Curl" + str(i), "rotation") for i in (1, 2, 3)]
        if not any(k in tracks for k in keys):
            continue
        if not all(k in tracks for k in keys):
            raise ValueError(f"Incomplete {side} finger tracks in {c.name}")
        fractions = np.stack(
            [
                Rotation.from_quat(tracks[key]).magnitude() / np.radians(angle)
                for key, angle in zip(keys, (67, 70, 55), strict=True)
            ]
        )
        fraction = fractions[0]
        if fraction.max() > 1.001 or not np.allclose(fractions, fraction, atol=1.0e-5):
            raise ValueError(f"Unexpected finger animation in {c.name}")
        append_track(
            doc,
            binary,
            clip,
            (helper, "translation"),
            (fraction[:, None] * move).astype("<f4"),
        )
        for bone, angle in zip([*old, thumb], angles, strict=True):
            values = Rotation.from_rotvec((fraction * angle)[:, None] * axis).as_quat()
            append_track(doc, binary, clip, (bone, "rotation"), values.astype("<f4"))


def articulate(a, doc, binary, bank, px):
    bind = a.transforms()
    joints = a.j.copy()
    values = a.w.copy()
    inv = list(a.inv)
    skin = doc["skins"][0]
    skin["joints"] = list(a.ids)
    nodes = doc["nodes"]
    for side, sign in [("Right", 1), ("Left", -1)]:
        ids, split, basis, region = mesh(a, side, px)
        w, params = optimize(bank, side, *region)
        h = a.names[side + "Hand"]
        old = [a.names[side + "Curl" + str(i)] for i in (1, 2, 3)]
        root = bind[h]
        convert = np.linalg.solve(root[:3, :3], basis) / px
        axis = -sign * convert[:, 2] / np.linalg.norm(convert[:, 2])

        # Settle the palm around the handle without moving the grasp marker.
        # The thumb opposes the fingers and needs a separate pivot.
        helper = len(nodes)
        thumb = helper + 1
        nodes[h]["children"].remove(old[0])
        nodes[h]["children"].append(helper)
        nodes.append({"name": side + "CurlPalm", "children": [old[0], thumb]})
        nodes.append({"name": side + "CurlThumb"})
        inv.extend([inv[a.ids.index(h)]] * 2)
        skin["joints"].extend([helper, thumb])
        layout = params[:12].reshape(4, 3)
        prev = np.zeros(2)
        for k, bone in enumerate([*old, thumb]):
            anchor = layout[k, :2]
            pivot = root.copy()
            pivot[:3, 3] += basis[:, :2] @ anchor / px
            inv[skin["joints"].index(bone)] = np.linalg.solve(
                pivot, root @ a.inv[a.ids.index(h)]
            )
            nodes[bone]["translation"] = (
                convert[:, :2] @ (anchor - (prev if k < 3 else 0))
            ).tolist()
            prev = anchor

        bones = [h, helper, *old, thumb, a.names[side + "ForeArm"]]
        joint_ids = np.array([skin["joints"].index(i) for i in bones])
        fore = (a.w[ids] * (a.j[ids] == joint_ids[-1])).sum(1) * (
            1 - smoothstep((region[0][split, 1] - 0.85) / 2.05)
        )
        joints[ids], values[ids] = influences(joint_ids, w[split], fore)
        animate(
            a,
            doc,
            binary,
            side,
            old,
            helper,
            thumb,
            axis,
            convert @ params[12:],
            layout[:, 2],
        )

    attr = doc["meshes"][0]["primitives"][0]["attributes"]
    for name, value in (("JOINTS_0", joints), ("WEIGHTS_0", values)):
        offset = slot(a, doc, attr[name], value)
        binary[offset : offset + value.nbytes] = value.tobytes()
    acc = doc["accessors"][skin["inverseBindMatrices"]]
    matrices = np.asarray(inv, dtype="<f4").transpose(0, 2, 1)
    acc["count"] = len(inv)
    doc["bufferViews"][acc["bufferView"]] = {
        "buffer": 0,
        "byteOffset": len(binary),
        "byteLength": matrices.nbytes,
    }
    binary.extend(matrices.tobytes())


def finish(path, px, samples):
    a, doc = subset(path, ("",))
    w = np.concatenate(
        [world_matrices(a, tracks_for(a, c))[:-1] for c in a.a.animations]
    )
    for side in ("Right", "Left"):
        cuff(a, side, w)
    index = doc["meshes"][0]["primitives"][0]["attributes"]["WEIGHTS_0"]
    offset = slot(a, doc, index, a.w)
    if np.any(a.w < 0) or not np.allclose(a.w.sum(1), 1):
        raise ValueError(f"{path.name} has invalid weights")
    hands = HandSurfaces(a)
    for c in a.a.animations:
        tr = sample_tracks(a, c, tracks_for(a, c), samples)
        for k, count in hands.intersections(world_matrices(a, tr)[:-1], px):
            raise ValueError(f"{c.name} key {k/samples}: {count} hand intersections")
    with path.open("r+b") as output:
        output.seek(path.stat().st_size - len(a.data) + offset)
        output.write(a.w.tobytes())
    return len(w) * samples


def build(src, dst, samples=4):
    bank = src.stem
    sizes = {"Soldier A": 34027, "Soldier B": 33946}
    if bank not in sizes or dst.name != src.name or samples < 1:
        raise ValueError(
            "Expected a shared Soldier A or B GLB and positive sample count"
        )
    if src.resolve() == dst.resolve() or dst.exists() and dst.samefile(src):
        raise ValueError("Use a separate output directory")
    a, doc = subset(src, ("",))
    if (
        len(a.v) != sizes[bank]
        or len(a.ids) != 30
        or (a.a.asset.extras or {}).get("playbackSubdivisions") != 12
    ):
        raise ValueError(
            "Expected the restored smooth soldier with the initial finger rig"
        )
    px = height(bank + "00") / reference_height(a.a.asset.extras, np.ptp(a.v[:, 1]))
    binary = bytearray(a.data)
    fit(a, doc, binary, bank, px)
    articulate(a, doc, binary, bank, px)
    dst.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        staged = Path(tmp) / dst.name
        save(staged, doc, binary)
        count = finish(staged, px, samples)
        staged.replace(dst)
    print(f"{bank} checked {count} poses across {len(doc['animations'])} clips")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    parser.add_argument("--samples", type=int, default=4)
    torch.set_num_threads(1)
    build(**vars(parser.parse_args()))
