"""Refit the hands and mace in a restored native Friar Tuck playback bank.

Run from the campaign staging directory with CastViewer assets available.
Use a separate output directory. Original timestamps and material assignments
are preserved, including the hidden keys of each weapon transition.
"""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import torch
from scipy.spatial.transform import Rotation

import tuck_restore_hand as hand
import tuck_restore_ik as arms
from batches import height, reference_height
from carryfit import subset
from hand_intersections import HandSurfaces
from repair_cast import append_track, save, tracks_for, validate
from soldier_restore import slot
from soldier_restore_arms import norm, unit
from soldier_restore_skin import smoothstep
from stock_playback import sample_tracks, world_matrices
from tuck_restore_hand import BASIS, CENTER, PIVOTS, SIDES
from tuck_restore_playback import polish
from tuck_restore_sprites import observations

NAME = "Friar Tuck"


def timeline(a):
    poses = []
    spans = {}
    for c in a.a.animations:
        w = world_matrices(a, tracks_for(a, c))[:-1]
        if len(w) != len(c.extras["frames"]) or c.name in spans:
            raise ValueError(f"Expected one native key per frame in {c.name}")
        spans[c.name] = slice(len(poses), len(poses) + len(w))
        poses.extend(w)
    return np.array(poses), spans


def write_track(doc, binary, node, path, values, spans, act=None):
    for c in doc["animations"]:
        sl = spans[c["name"]]
        if act is not None and not np.any(act[sl]):
            continue
        data = values[sl]
        values1 = validate(
            np.vstack([data, data[:1]]), path, len(data), c["extras"]["loop"]
        )
        append_track(doc, binary, c, (node, path), values1)


def sleeve(j, values, h, fw, d):
    """Redistribute the old wrist influence to the sleeve. Taper along the cuff."""
    m = 1 - smoothstep((d - 0.05) / 1.94)
    j[j == h] = fw
    double = (j == fw).sum(1) > 1
    fsum = (values[double] * (j[double] == fw)).sum(1)
    values[double] = np.where(j[double] == fw, 0, values[double])
    rows = np.flatnonzero(double)
    col = np.argmax(j[rows] == fw, 1)
    values[rows, col] = fsum
    j[values == 0] = 0
    use = m > 0
    values[use] = np.column_stack([m[use], 1 - m[use], np.zeros((use.sum(), 2))])
    j[use] = np.array([h, fw, 0, 0])


def rework(a, doc, w, spans, scale, rotations):
    bind = a.transforms()
    surface = hand.surface(a, scale)
    skin = doc["skins"][0]
    skin["joints"] = list(a.ids)
    nodes = doc["nodes"]
    inv = list(a.inv)
    j = a.j.copy()
    values = a.w.copy()
    binary = bytearray(a.data)
    prop = a.names["Mace"]
    active = norm(w[:, prop, :3, 1]) > 0.5
    for i, side in enumerate(SIDES):
        # Rebase the wrist at the real cuff, preserving bind geometry.
        shoulder, arm, fore, hand_id = [
            a.names[side + name] for name in ("Shoulder", "Arm", "ForeArm", "Hand")
        ]
        pivot = PIVOTS[i]
        wrist = bind[hand_id].copy()
        wrist[:3, 3] = pivot / scale
        nodes[hand_id]["translation"] = np.linalg.solve(bind[fore], wrist[:, 3])[
            :3
        ].tolist()
        h = a.ids.index(hand_id)
        fw = a.ids.index(fore)
        neutral = bind[hand_id] @ a.inv[h]
        inv[h] = np.linalg.solve(wrist, neutral)
        parent = w[:, shoulder, :3, :3]
        for rotation, node in zip(rotations, [arm, fore, hand_id], strict=True):
            bone = rotation[:, i] @ bind[node, :3, :3]
            local = np.linalg.solve(parent, bone)
            write_track(
                doc,
                binary,
                node,
                "rotation",
                Rotation.from_matrix(local).as_quat(),
                spans,
            )
            parent = bone
        xyz, f, sub, ids, d = hand.patch(surface, side)
        sleeve(j, values, h, fw, d)
        if i:
            continue
        nodes[hand_id]["children"] = []
        v, initial, finger, thumb = hand.weights(xyz, sub)
        layout, weights = hand.solve(v, initial, finger, thumb, f, sub)
        inverse = surface[1]
        fk = [h]
        prev = pivot
        for k, (x, y, angle) in enumerate(layout):
            name = "RightCurl" + (str(k + 1) if k < 3 else "Thumb")
            position = CENTER + BASIS[:, :2] @ [x, y]
            T = wrist.copy()
            T[:3, 3] = position / scale
            inv.append(np.linalg.solve(T, neutral))
            node = len(nodes)
            parent = hand_id if k in (0, 3) else node - 1
            fk.append(len(skin["joints"]))
            skin["joints"].append(node)
            nodes[parent].setdefault("children", []).append(node)
            origin = pivot if k in (0, 3) else prev
            offset = np.linalg.solve(wrist[:3, :3], (position - origin) / scale)
            nodes.append({"name": name, "translation": offset.tolist()})
            axis = unit(np.linalg.solve(wrist[:3, :3], BASIS[:, 2]))
            tr = Rotation.from_rotvec(active[:, None] * axis * angle).as_quat()
            write_track(doc, binary, node, "rotation", tr, spans, act=active)
            prev = position
        mask1 = np.isin(inverse, ids) & (d < 0.01)
        rem = np.searchsorted(ids, inverse[mask1])
        ww = weights[rem]
        slots = np.argsort(-ww, axis=1)[:, :4]
        assigned = np.take_along_axis(ww, slots, 1)
        if not np.allclose(assigned.sum(1), 1):
            raise ValueError("Too many finger influences")
        j[mask1] = np.asarray(fk)[slots]
        values[mask1] = assigned
        # Lock weapon to hand between samples as well as on the native frames.
        down = np.column_stack([BASIS[:, 0], BASIS[:, 2], -BASIS[:, 1]])
        R = np.linalg.solve(wrist[:3, :3], down)
        mag = norm(R.T)
        marker = len(nodes)
        nodes[hand_id]["children"].append(marker)
        nodes.append(
            {
                "name": "RightGrasp",
                "children": [prop],
                "translation": np.linalg.solve(
                    wrist[:3, :3], (CENTER - pivot) / scale
                ).tolist(),
                "scale": mag.tolist(),
                "rotation": Rotation.from_matrix(R / mag).as_quat().tolist(),
            }
        )
        doc["scenes"][0]["nodes"].remove(prop)
        write_track(
            doc, binary, prop, "translation", np.zeros((len(w), 3)), spans, act=active
        )
        write_track(
            doc,
            binary,
            prop,
            "rotation",
            np.tile([0.0, 0.0, 0.0, 1.0], (len(w), 1)),
            spans,
            act=active,
        )
    j[values <= 0] = 0
    if np.min(values) < -1.0e-7 or not np.allclose(values.sum(1), 1):
        raise ValueError("Invalid skin weights")
    attr = doc["meshes"][0]["primitives"][0]["attributes"]
    for name, data in (("JOINTS_0", j), ("WEIGHTS_0", values.clip(min=0))):
        offset = slot(a, doc, attr[name], data)
        binary[offset : offset + data.nbytes] = data.tobytes()
    acc = doc["accessors"][skin["inverseBindMatrices"]]
    mat = np.asarray(inv, dtype="<f4").transpose(0, 2, 1)
    acc["count"] = len(inv)
    doc["bufferViews"][acc["bufferView"]] = {
        "buffer": 0,
        "byteOffset": len(binary),
        "byteLength": mat.nbytes,
    }
    binary.extend(mat.tobytes())
    return binary


def check(path, a, scale, samples):
    b, _ = subset(path, ("",))
    if not np.allclose(a.skin(a.transforms()), b.skin(b.transforms()), atol=2.0e-6):
        raise ValueError("Bind geometry changed")
    hands = HandSurfaces(b)
    for old, c in zip(a.a.animations, b.a.animations, strict=True):
        if (
            c.name != old.name
            or c.extras != old.extras
            or not np.array_equal(
                a.get(old.samplers[0].input), b.get(c.samplers[0].input)
            )
        ):
            raise ValueError(f"Clip timing or metadata changed in {old.name}")
        tr = sample_tracks(b, c, tracks_for(b, c), samples)
        w = world_matrices(b, tr)[:-1]
        for k, count in hands.intersections(w, scale):
            raise ValueError(f"{c.name} key {k/samples}: {count} hand intersections")
        marker = w[:, b.names["RightGrasp"]]
        mace = w[:, b.names["Mace"]]
        visible = norm(mace[:, :3, 1]) > 0.99
        if not np.allclose(marker[visible], mace[visible], atol=1.0e-5):
            raise ValueError("Mace left its grip")


def build(src, dst, samples=18):
    if src.name != NAME + ".glb" or dst.name != src.name or samples < 1:
        raise ValueError("Expected a native Friar Tuck.glb and positive sample count")
    if src.resolve() == dst.resolve() or dst.exists() and dst.samefile(src):
        raise ValueError("Use a separate output directory")
    a, doc = subset(src, ("",))
    if (
        len(a.v) != 34384
        or len(a.ids) != 28
        or a.names.get("Mace") not in doc["scenes"][0]["nodes"]
        or any(a.nodes[a.names[s + "Hand"]].children for s in SIDES)
    ):
        raise ValueError("Expected restored Friar Tuck with an unmodified hand rig")
    scale = height(NAME) / reference_height(a.a.asset.extras, np.ptp(a.v[:, 1]))
    w, spans = timeline(a)
    params = arms.setup(a, w, spans, scale)
    targets = observations(params, spans)
    rotations = arms.solve(params, targets)
    solution = polish(a, scale, rotations, params)
    binary = rework(a, doc, w, spans, scale, solution)
    dst.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        staged = Path(tmp) / dst.name
        save(staged, doc, binary)
        check(staged, a, scale, samples)
        staged.replace(dst)
    print(f"{NAME} checked {len(w)*samples} poses across {len(spans)} clips")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    parser.add_argument("--samples", type=int, default=18)
    torch.set_num_threads(1)
    build(**vars(parser.parse_args()))
