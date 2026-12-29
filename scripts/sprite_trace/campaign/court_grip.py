"""Fit court gloves and sword grips to restored character skins.

Run in output/cast with the repository and campaign scripts on PYTHONPATH.
Use single-threaded BLAS and OMP for this small CPU solve. Pass the restored
bank GLB and a separate output path. Apply foot_heading after this stage.
"""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from carryfit import subset
from cast_export import export
from guard_restore_hand import Layout, palm_frame, reskin
from leg_posture import SIDES, leg_tracks, orientation, swing, transpose, unit
from repair_cast import append_track, save, validate
from scipy.optimize import minimize
from scipy.spatial.transform import Rotation
from stock_playback import world_matrices

# Measured wrist-to-palm depth, transverse offset, normalized thumb seed.
# Longchamp's broad cuff covers considerably more of his wrist than the gloves.
_HANDS = {
    "Sherif": (0.120, 0.024, 30),
    "Guisbourne": (0.134, 0.021, 27),
    "Longchamp": (0.194, 0.013, 18),
    "Longchamp Dead": (0.105, 0.033, 29),
}


def layout(bank):
    depth, z, scale = _HANDS[bank]
    h = depth - 0.12
    pivots = [
        (-0.038, h + 0.115, 0.82),
        (-0.046, h + 0.161, 0.58),
        (-0.032, h + 0.190, 0.65),
        (0.020, h + 0.081, -0.1),
        (0.029, h + 0.115, -0.32),
    ]
    return Layout(
        tuple((x * scale, -y * scale, r) for x, y, r in pivots),
        tuple((y + h) * scale for y in (0.115, 0.163, 0.194, 0.081, 0.115)),
        tuple(w * scale for w in (0.061, 0.037, 0.036, 0.056, 0.034)),
        (-0.003 * scale, -depth * scale, z * scale),
    ), scale


def glove(a, doc, data, bank):
    plan, scale = layout(bank)
    b = a.transforms()
    attrib = doc["meshes"][0]["primitives"][0]["attributes"]
    skin = doc["skins"][0]
    inverse = list(a.inv)
    joints = a.j.copy()
    weights = a.w.copy()
    nodes = doc["nodes"]
    hands = {}
    xyz = a.skin(b)
    for side in SIDES:
        hand = a.names[side + "Hand"]
        wrist = b[hand, :3, 3]
        ref = palm_frame(side)
        local = np.linalg.solve(b[hand, :3, :3], ref)
        axis = local[:, 2] / np.linalg.norm(local[:, 2])
        idx = [a.ids.index(hand)]
        bones = []
        for i, (x, y, angle) in enumerate(plan.pivots):
            if i in (0, 3):
                parent, previous = hand, wrist
            pivot = wrist + ref @ np.array([x, y, 0.0]) / scale
            child = len(nodes)
            name = side + ("Curl" + str(i + 1) if i < 3 else "CurlThumb" + str(i - 2))
            nodes.append(
                {
                    "name": name,
                    "translation": np.linalg.solve(
                        b[hand, :3, :3], pivot - previous
                    ).tolist(),
                }
            )
            nodes[parent].setdefault("children", []).append(child)
            idx.append(len(inverse))
            skin["joints"].append(child)
            origin = b[hand].copy()
            origin[:3, 3] = pivot
            inverse.append(np.linalg.solve(origin, b[hand] @ a.inv[idx[0]]))
            bones.append((child, (1 if side == "Right" else -1) * axis * angle))
            parent, previous = child, pivot
        reskin(a, joints, weights, plan, (xyz - wrist) @ ref * scale, idx)
        hands[side] = bones
    for field, v in [("JOINTS_0", joints), ("WEIGHTS_0", weights)]:
        acc = doc["accessors"][attrib[field]]
        view = doc["bufferViews"][acc["bufferView"]]
        if (
            view.get("byteStride")
            or acc.get("byteOffset")
            or view["byteLength"] != v.nbytes
            or a.get(attrib[field]).dtype != v.dtype
        ):
            raise ValueError(f"Unsupported {field} layout")
        offset = view.get("byteOffset", 0)
        data[offset : offset + v.nbytes] = v.tobytes()
    matrices = np.asarray(inverse, dtype="<f4").transpose(0, 2, 1)
    acc = doc["accessors"][skin["inverseBindMatrices"]]
    doc["bufferViews"][acc["bufferView"]] = {
        "buffer": 0,
        "byteOffset": len(data),
        "byteLength": matrices.nbytes,
    }
    acc["count"] = len(inverse)
    data.extend(matrices.tobytes())
    return hands


def grasp(w, tr, a):
    if ("Sword", "scale") not in tr:
        return np.zeros(len(w), bool)
    shown = tr["Sword", "scale"][:, 1] > 0.1
    distance = np.linalg.norm(
        tr["Sword", "translation"] - tr["Scabbard", "translation"], axis=1
    )
    # A resting hand can pass near a sheathed sword. Require an actual
    # draw or a blade clear of the belt elsewhere in this same motion.
    if not (shown & (distance > 0.33)).any():
        return np.zeros(len(w), bool)
    return shown & (
        np.linalg.norm(
            w[:, a.names["RightHand"], :3, 3] - tr["Sword", "translation"], axis=1
        )
        < 0.34
    )


def fit(a, bank, b, w, target, shaft, edges, releases):
    import torch
    from soldier_restore_arms import rotations

    def t(v):
        return torch.as_tensor(v, dtype=torch.float64)

    def sq(x):
        return x.square().sum()

    plan, scale = layout(bank)
    u, e, h = [a.names["Right" + x] for x in ("Arm", "ForeArm", "Hand")]
    start, elbow, wrist = [w[:, j, :3, 3] for j in (u, e, h)]
    hand = orientation(w[:, h]) @ orientation(b[h]).T
    fore = orientation(w[:, e]) @ orientation(b[e]).T
    frame = hand @ palm_frame("Right")
    grip = frame @ np.array(plan.grasp) / scale
    segment = t(np.stack([elbow - start, wrist - elbow, grip], 1) * 30)
    goal = t((target - start) * 30)
    original = t(np.stack([elbow - start, wrist - start], 1) * 30)
    axis = t(frame[:, :, 2])
    desired = t(shaft)
    relative = t(hand @ transpose(fore))
    left, right = edges.T
    parent = t(orientation(w[:, a.names["RightShoulder"]]))
    original_rot = t(orientation(w[:, [u, e, h]]))

    if releases:
        last, dropped = zip(*releases)
        boundary = t(np.stack(dropped))
        last = np.array(last)

    def loss(x):
        d = torch.tensor(x.reshape(-1, 3, 3), requires_grad=True)
        rot = rotations(d)
        moved = (rot @ segment[..., None]).squeeze(-1).cumsum(1)
        cosine = ((rot[:, 2] @ axis[..., None]).squeeze(-1) * desired).sum(-1)
        trace = (rot[:, 2] @ relative * rot[:, 1]).sum((1, 2))
        value = (
            4 * sq(moved[:, 2] - goal)
            + 0.17 * sq(moved[:, 1] - original[:, 1])
            + 0.30 * sq(moved[:, 0] - original[:, 0])
            + 8 * (1 - cosine.square()).sum()
            + 0.9 * sq(d)
            + 18 * sq((2.46 - trace).relu())
            + 1.6 * sq(d[left] - d[right])
        )
        # Penalize turns near the quaternion interpolation singularity.
        world = rot @ original_rot
        parents = torch.cat([parent[:, None], world[:, :2]], dim=1)
        local = parents.transpose(-1, -2) @ world
        cosine = ((local[left] * local[right]).sum((2, 3)) - 1) * 0.5
        value += 180 * sq((-0.71 - cosine).relu())
        # A dropped weapon stops tracking the palm. Retain the first
        # released forearm orientation as a boundary for the last grasp.
        if releases:
            cosine = ((local[last, 1] * boundary).sum((1, 2)) - 1) * 0.5
            value += 210 * sq((-0.45 - cosine).relu())
        value.backward()
        return value.item(), d.grad.numpy().ravel()

    result = minimize(
        loss, np.zeros(len(w) * 9), jac=True, method="L-BFGS-B", options={"maxiter": 65}
    )
    if not np.isfinite(result.fun):
        raise ValueError("Nonfinite grip fit")
    rot = rotations(t(result.x.reshape(-1, 3, 3))).numpy()
    change = {}
    parent = orientation(w[:, a.names["RightShoulder"]])
    for i, node in enumerate((u, e, h)):
        current = rot[:, i] @ orientation(w[:, node])
        change[a.nodes[node].name, "rotation"] = Rotation.from_matrix(
            transpose(parent) @ current
        ).as_quat()
        parent = current
    palm = start + (rot @ segment.numpy()[..., None]).squeeze(-1).sum(1) / 30
    return change, palm


def reference_pose(a, doc, bank):
    if bank != "Guisbourne":
        return None
    clip = next(c for c in doc["animations"] if c["name"] == "WaitingSword")
    return world_matrices(a, leg_tracks(a, clip))[0]


def gait(a, w, tr, stance):
    # The sword arm stays in guard in the strafe and forward/backward
    # steps. Keep shoulder travel and the small changes in the blade angle.
    shoulder, arm, fore, hand = [
        a.names["Right" + name] for name in ("Shoulder", "Arm", "ForeArm", "Hand")
    ]
    parent = orientation(w[:, shoulder])
    for node in (arm, fore, hand):
        rotation = orientation(stance[node])
        delta = Rotation.from_matrix(orientation(w[:, node]) @ rotation.T).as_rotvec()
        current = Rotation.from_rotvec(0.095 * delta).as_matrix() @ rotation
        tr[a.nodes[node].name, "rotation"] = Rotation.from_matrix(
            transpose(parent) @ current
        ).as_quat()
        parent = current
    sword = a.names["Sword"]
    grip = stance[sword, :3, 3] + w[:, arm, :3, 3] - stance[arm, :3, 3]
    tr["Sword", "translation"] = grip + 0.13 * (tr["Sword", "translation"] - grip)
    return world_matrices(a, tr)


def resting(a, w, tr, px, back):
    # Elbow and wrist positions in the prone views. The left forearm
    # extends outward and the right forearm lies beside the robe.
    targets = (
        [("Left", [12.4, 1.9, -9.2], [15.0, 1.4, -2.5])]
        if back
        else [
            ("Left", [13.1, 2.0, 9.2], [19.1, 1.8, 12.5]),
            ("Right", [-10, 1.9, 11.6], [-11, 1.6, 4.6]),
        ]
    )
    for side, elbow, wrist in targets:
        shoulder, arm, fore, hand = [
            a.names[side + x] for x in ("Shoulder", "Arm", "ForeArm", "Hand")
        ]
        parent = orientation(w[:, shoulder])
        root = w[:, arm, :3, 3] * px
        for node, child, goal in ((arm, fore, elbow), (fore, hand, wrist)):
            previous = w[:, child, :3, 3] - w[:, node, :3, 3]
            direction = unit(goal - root)
            result = swing(unit(previous), direction, orientation(w[:, node]))
            tr[a.nodes[node].name, "rotation"] = Rotation.from_matrix(
                transpose(parent) @ result
            ).as_quat()
            root = root + direction * np.linalg.norm(previous, axis=1)[:, None] * px
            parent = result


def build(src, dst):
    if src.resolve() == dst.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Use separate output")
    bank = "Sherif" if src.stem == "sherif" else src.stem
    if bank not in _HANDS:
        raise ValueError(src.stem)
    a, doc = subset(src, ())
    data = bytearray(a.data)
    b = a.transforms()
    rigs = glove(a, doc, data, bank)
    stance = reference_pose(a, doc, bank)
    clips = []
    edges = []
    releases = []
    samples = []
    targets = []
    axes = []
    n = 0
    for c in doc["animations"]:
        tr = leg_tracks(a, c)
        w = world_matrices(a, tr)
        altered = set()
        if stance is not None and c["name"] in (
            "WalkingSword",
            "WalkingBackwardsSword",
            "StrafingRightSword",
            "StrafingLeftSword",
        ):
            w = gait(a, w, tr, stance)
        if bank == "Longchamp Dead" and c["name"].startswith("BeingDead"):
            from batches import height

            resting(
                a, w, tr, height(bank) / np.ptp(a.v[:, 1]), "FallenBack" in c["name"]
            )
            altered = {(s + x, "rotation") for s in SIDES for x in ("Arm", "ForeArm")}
        use = grasp(w, tr, a)
        use[-1] = False
        idx = np.flatnonzero(use)
        sl = slice(n, n + len(idx))
        if len(idx):
            samples.extend(w[idx])
            targets.extend(tr["Sword", "translation"][idx])
            axes.extend(
                Rotation.from_quat(tr["Sword", "rotation"][idx]).as_matrix()[:, :, 1]
            )
            edges.extend((n + i, n + i + 1) for i in np.flatnonzero(np.diff(idx) == 1))
            if c["extras"]["loop"] and use[0] and use[-2]:
                edges.append((n, n + len(idx) - 1))
            if bank == "Guisbourne" and idx[-1] + 1 < len(w) - 1:
                released = tr["RightForeArm", "rotation"][idx[-1] + 1]
                releases.append((sl.stop - 1, Rotation.from_quat(released).as_matrix()))
            n += len(idx)
        clips.append((c, tr, w, idx, sl, altered))
    if n:
        change, palm = fit(
            a,
            bank,
            b,
            np.array(samples),
            np.array(targets),
            np.array(axes),
            np.array(edges),
            releases,
        )
    for c, tr, w, idx, sl, altered in clips:

        def write(node, key, vals, c=c, w=w):
            append_track(
                doc,
                data,
                c,
                (node, key),
                validate(vals, key, len(w) - 1, c["extras"]["loop"]),
            )

        for key in sorted(altered):
            write(a.names[key[0]], key[1], tr[key])
        if len(idx):
            for key, values in change.items():
                v = tr[key].copy()
                v[idx] = values[sl]
                write(a.names[key[0]], key[1], v)
            grip = tr["Sword", "translation"].copy()
            hilt = grip[idx]
            distance = np.linalg.norm(hilt - tr["Scabbard", "translation"][idx], axis=1)
            draw = c["name"] in (
                "TransitionRaisingSword",
                "TransitionLoweringSword",
                "TransitionCharging",
            )
            move = distance > 0.64 if draw else np.ones(len(idx), bool)
            grip[idx[move]] = palm[sl][move]
            write(a.names["Sword"], "translation", grip)
        for side in SIDES:
            strength = np.full(len(w), 0.16 if bank == "Longchamp Dead" else 0.23)
            if side == "Right":
                strength[idx] = 1
            for node, axis in rigs[side]:
                write(
                    node,
                    "rotation",
                    Rotation.from_rotvec(strength[:, None] * axis).as_quat(),
                )
    dst.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        staged = Path(tmp) / dst.name
        save(staged, doc, data)
        export(staged, dst)
    return n


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    print(build(**vars(p.parse_args())))
