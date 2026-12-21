"""Fit the Sheriff's hands to his belt and chin on the five relaxed idle tracks.

Run after the general motion pass. This writes a merge_poses patch for the
shared Sheriff design. It leaves weapon tracks and combat stances unchanged.
"""

import argparse
import copy
import json
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.spatial.transform import Rotation

from carryfit import iou, native, rendered, save, subset
from fastbake import Fast, height
from roster import source

IDLE = (
    "WaitingUpright",
    "WaitingUprightBored",
    "WaitingUprightBoredRandom",
    "TransitionWaitingUprightBoredWaitingUpright",
    "TransitionWaitingUprightWaitingUprightBored",
)


def unit(v):
    return v / np.linalg.norm(v)


def align(a, b):
    a, b = unit(a), unit(b)
    return Rotation.from_quat(np.r_[np.cross(a, b), 1 + a @ b]).as_matrix()


def solve(m, M, bind, H, side, gesture):
    """Two-bone fit with an outward pole until the elbow swings forward."""
    sign = 1 if side == "Left" else -1
    shoulder, arm, fore, hand = [
        m.names[side + s] for s in ("Shoulder", "Arm", "ForeArm", "Hand")
    ]
    hip = M[m.names["Hips"], :3, 3]
    face = M[m.names["Head"], :3, 3]
    start = M[arm, :3, 3]
    belt = hip + H * np.array([sign * 0.128, 0.047, 0.064])
    positions = [
        belt,
        hip + H * np.array([-0.077, 0.081, 0.122]),
        hip + H * np.array([-0.025, 0.162, 0.14]),
        face + H * np.array([-0.028, -0.037, 0.073]),
    ]
    palm = positions[gesture]
    pole = np.array(
        [
            (sign, -0.56, -0.56, -0.24)[gesture],
            (-0.08, -0.32, -0.86, -1)[gesture],
            (-0.47, 0.1, 0.38, 0.95)[gesture],
        ]
    )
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
        arm: np.linalg.solve(M[shoulder, :3, :3], arm_rotation),
        fore: np.linalg.solve(arm_rotation, fore_rotation),
        hand: np.linalg.solve(fore_rotation, hand_rotation),
    }


def patch_clip(m, actor, clip, binary, H):
    bind = m.transforms()
    count = len(clip.extras["frames"])
    random = clip.name == "WaitingUprightBoredRandom"
    if random and count != 8:
        raise ValueError("Expected the eight-frame chin gesture")
    samples = []
    for k, world in enumerate(actor.matrices(clip.name, count)):
        M = world[len(m.ids) :]
        pose = solve(m, M, bind, H, "Left", 0)
        pose.update(solve(m, M, bind, H, "Right", min(k, 7 - k) if random else 0))
        samples.append(pose)
    samples.append(samples[0] if clip.extras["loop"] else samples[-1])
    for channel in clip.channels:
        joint = channel.target.node
        if joint not in samples[0] or channel.target.path != "rotation":
            continue
        sampler = clip.samplers[channel.sampler]
        values = (
            Rotation.from_matrix([s[joint] for s in samples]).as_quat().astype("<f4")
        )
        for i in range(1, len(values)):
            if values[i] @ values[i - 1] < 0:
                values[i] *= -1
        acc = copy.deepcopy(m.a.accessors[sampler.output])
        if acc.count != len(values):
            raise ValueError("Unexpected rotation timeline")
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


def fit(models, out):
    bank = source("Sherif")
    p = json.loads((bank / "manifest.json").read_bytes())["profiles"][0]
    m, doc = subset(models / "Sherif.glb", IDLE)
    actor = Fast("Sherif", height("Sherif"), 2, model=m)
    H = np.ptp(m.skin(m.transforms())[:, 1])
    binary = bytearray(m.data)
    folder = out / "banks/Cast Sherif.rhs.d"
    frames = folder / "frames"
    frames.mkdir(exist_ok=True, parents=True)
    (out / "models").mkdir(exist_ok=True, parents=True)
    groups = {}
    for name in IDLE:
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
        patch_clip(m, actor, actor.clips[name], binary, H)
        m.data = bytes(binary)
        after = []
        for k, mat in enumerate(actor.matrices(name, count)):
            for d, frame in enumerate(actor.render(mat)):
                after.append(iou(targets[k][d], rendered(frame)))
                raw, w, h, x, y = frame
                filename = f"sheriff-{name}-{k}-{d}.png"
                Image.frombytes("RGB", (w, h), raw).save(
                    frames / filename, compress_level=1
                )
                rows[d]["path"] = "frames"
                rows[d]["frames"][k].update(
                    file=filename,
                    offset_x=p["center_x"] + x,
                    offset_y=p["center_y"] + y,
                )
        print(name, np.mean(before), np.mean(after), flush=True)
    (folder / "patch.json").write_text(json.dumps(groups))
    save(out / "models/Sherif.glb", m, doc, binary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", type=Path, default=Path("refinement/new/models"))
    parser.add_argument("--out", type=Path, default=Path("sheriff"))
    args = parser.parse_args()
    if args.models.resolve() == (args.out / "models").resolve():
        parser.error("Use a separate output directory")
    fit(args.models, args.out)
