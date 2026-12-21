"""Fit hands and equipment tracks and bake replacement rows for selected actions."""

import copy
import json

import numpy as np
from PIL import Image
from scipy.spatial.transform import Rotation


def unit(v):
    return v / np.linalg.norm(v)


def align(a, b):
    a, b = unit(a), unit(b)
    return Rotation.from_quat(np.r_[np.cross(a, b), 1 + a @ b]).as_matrix()


def arm_pose(m, M, bind, H, side, palm, pole):
    """Two-bone fit to a world-space palm target and elbow pole."""
    shoulder, arm, fore, hand = [
        m.names[side + s] for s in ("Shoulder", "Arm", "ForeArm", "Hand")
    ]
    start = M[arm, :3, 3]
    u = bind[fore, :3, 3] - bind[arm, :3, 3]
    v = bind[hand, :3, 3] - bind[fore, :3, 3]
    upper = np.linalg.norm(u)
    lower = np.linalg.norm(v) + 0.032 * H
    axis = unit(palm - start)
    length = np.clip(
        np.linalg.norm(palm - start),
        abs(upper - lower) + 0.001 * H,
        upper + lower - 0.001 * H,
    )
    along = (upper**2 - lower**2 + length**2) / (2 * length)
    bend = unit(pole - axis * (axis @ pole))
    elbow = axis * along + bend * np.sqrt(max(0, upper**2 - along**2))
    down = axis * length - elbow
    arm_rotation = align(u, elbow) @ bind[arm, :3, :3]
    fore_rotation = align(v, down) @ bind[fore, :3, :3]
    hand_rotation = fore_rotation @ np.linalg.solve(
        bind[fore, :3, :3], bind[hand, :3, :3]
    )
    return {
        (arm, "rotation"): np.linalg.solve(M[shoulder, :3, :3], arm_rotation),
        (fore, "rotation"): np.linalg.solve(arm_rotation, fore_rotation),
        (hand, "rotation"): np.linalg.solve(fore_rotation, hand_rotation),
    }


def patch_clip(m, actor, clip, binary, H, pose_at):
    bind = m.transforms()
    count = len(clip.extras["frames"])
    samples = [
        pose_at(m, world[len(m.ids) :], bind, H, clip.name, k, count)
        for k, world in enumerate(actor.matrices(clip.name, count))
    ]
    samples.append(samples[0] if clip.extras["loop"] else samples[-1])
    tracks = {(c.target.node, c.target.path) for c in clip.channels}
    missing = samples[0].keys() - tracks
    if missing:
        raise ValueError(f"{clip.name} lacks channels for {missing}")
    for channel in clip.channels:
        key = channel.target.node, channel.target.path
        if key not in samples[0]:
            continue
        sampler = clip.samplers[channel.sampler]
        values = np.asarray([sample[key] for sample in samples], dtype="<f4")
        if channel.target.path == "rotation":
            values = Rotation.from_matrix(values).as_quat().astype("<f4")
            for i in range(1, len(values)):
                if values[i] @ values[i - 1] < 0:
                    values[i] *= -1
        acc = copy.deepcopy(m.a.accessors[sampler.output])
        if acc.count != len(values):
            raise ValueError("Unexpected track length")
        view = copy.deepcopy(m.a.bufferViews[acc.bufferView])
        view.byteOffset = len(binary)
        view.byteLength = values.nbytes
        binary.extend(values.tobytes())
        acc.bufferView = len(m.a.bufferViews)
        acc.byteOffset = 0
        if acc.min:
            acc.min = values.min(0).tolist()
            acc.max = values.max(0).tolist()
        sampler.output = len(m.a.accessors)
        m.a.bufferViews.append(view)
        m.a.accessors.append(acc)


def fit(models, out, who, actions, prefix, pose_at):
    from carryfit import iou, native, rendered, save, subset
    from fastbake import Fast, height
    from roster import source

    bank = source(who)
    p = json.loads((bank / "manifest.json").read_bytes())["profiles"][0]
    m, doc = subset(models / f"{who}.glb", actions)
    actor = Fast(who, height(who), 2, model=m)
    H = np.ptp(m.skin(m.transforms())[:, 1])
    binary = bytearray(m.data)
    folder = out / f"banks/Cast {who}.rhs.d"
    frames = folder / "frames"
    frames.mkdir(exist_ok=True, parents=True)
    (out / "models").mkdir(exist_ok=True, parents=True)
    groups = {}
    for name in actions:
        rows = sorted(
            [r for r in p["rows"] if r["action"] == name], key=lambda r: r["direction"]
        )
        if [r["direction"] for r in rows] != list(range(16)):
            raise ValueError(name)
        groups[name] = rows
        count = len(rows[0]["frames"])
        targets = [[native(bank, p, r, k) for r in rows] for k in range(count)]
        before = [
            iou(targets[k][d], rendered(f))
            for k, mat in enumerate(actor.matrices(name, count))
            for d, f in enumerate(actor.render(mat))
        ]
        patch_clip(m, actor, actor.clips[name], binary, H, pose_at)
        m.data = bytes(binary)
        after = []
        for k, mat in enumerate(actor.matrices(name, count)):
            for d, frame in enumerate(actor.render(mat)):
                after.append(iou(targets[k][d], rendered(frame)))
                raw, w, h, x, y = frame
                filename = f"{prefix}-{name}-{k}-{d}.png"
                Image.frombytes("RGB", (w, h), raw).save(
                    frames / filename, compress_level=1
                )
                rows[d]["path"] = "frames"
                rows[d]["frames"][k].update(
                    file=filename,
                    offset_x=p["center_x"] + x,
                    offset_y=p["center_y"] + y,
                )
        print(who, name, np.mean(before), np.mean(after), flush=True)
    (folder / "patch.json").write_text(json.dumps(groups))
    save(out / f"models/{who}.glb", m, doc, binary)
