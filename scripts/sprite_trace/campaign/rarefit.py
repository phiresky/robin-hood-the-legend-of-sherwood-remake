"""Refine three outlier moves. Run from the cast staging directory.

Run rarefit.py --out rare against the base models/ directory. The output
contains complete GLBs in models/ and single-action patch.json files plus
their images in banks/. Give the output directory to merge_poses.py.
"""

import argparse
import copy
import json
from pathlib import Path

import numpy as np
from carryfit import iou, native, rendered, save, solve, subset
from fastbake import Fast, height
from PIL import Image
from roster import source
from scipy.spatial.transform import Rotation as R

ACTIONS = {
    "WillScarlet": "TransitionWaitingCrouchedClimbingWallDownCrenel",
    "MerryManB": "ExecutingSword",
    **{f"Soldier B0{i}": "Special" for i in range(6)},
}


def unit(v):
    return v / np.linalg.norm(v)


def align(a, b):
    a, b = unit(a), unit(b)
    return R.from_quat(np.r_[np.cross(a, b), 1 + a @ b]).as_matrix()


def rot(axis, degrees):
    return R.from_euler(axis, degrees, degrees=True).as_matrix()


class Pose:
    """World-space posing with local joint keys and rigid equipment."""

    def __init__(self, m, tracks, k, zoom):
        self.m = m
        self.names = m.names
        self.parents = {
            m.nodes[c].name: i for i, n in enumerate(m.nodes) for c in n.children
        }
        self.p = {key: t[k].copy() for key, t in tracks.items()}
        self.px = 2 / zoom

    def matrices(self):
        return self.m.transforms(self.p)

    def set_world(self, bone, world):
        basis = self.matrices()[self.parents[bone], :3, :3]
        local = np.linalg.solve(basis, world)
        self.p[bone, "rotation"] = R.from_matrix(
            local / np.linalg.norm(local, axis=0)
        ).as_quat()

    def aim(self, bone, end, direction):
        M = self.matrices()
        bone_mat = M[self.names[bone]]
        v = M[self.names[end], :3, 3] - bone_mat[:3, 3]
        self.set_world(bone, align(v, direction) @ bone_mat[:3, :3])

    def grip(self, prop, center, axis):
        """Aim the weapon along local +Y and solve both elbows toward the grip."""
        axis = unit(axis)
        self.p[prop, "translation"] = center
        self.p[prop, "rotation"] = R.from_matrix(align([0.0, 1.0, 0.0], axis)).as_quat()
        for side, sign in (("Left", 1), ("Right", -1)):
            a, b, c = (side + s for s in ("Arm", "ForeArm", "Hand"))
            start, elbow, wrist = self.matrices()[
                [self.names[n] for n in (a, b, c)], :3, 3
            ]
            span = 5 if prop == "Pole" else 3
            goal = center + axis * span * self.px * sign * (-1 if prop == "Pole" else 1)
            vector = goal - start
            l1, l2 = np.linalg.norm(elbow - start), np.linalg.norm(wrist - elbow)
            dist = np.clip(np.linalg.norm(vector), abs(l1 - l2) + 1e-4, l1 + l2 - 1e-4)
            along = (l1 * l1 + dist * dist - l2 * l2) / (2 * dist)
            normal = unit(vector)
            pole = np.array([sign, -1, -0.5])
            bend = unit(pole - normal * (pole @ normal))
            upper = normal * along + bend * np.sqrt(max(0, l1 * l1 - along * along))
            self.aim(a, b, upper)
            self.aim(b, c, normal * dist - upper)

    def turn(self, rotation):
        M = self.matrices()
        hips = M[self.names["Hips"]]
        self.set_world("Hips", rotation @ hips[:3, :3])
        pivot = hips[:3, 3]
        for (n, kind), v in self.p.items():
            if kind == "translation" and n != "Hips":
                self.p[n, kind] = rotation @ (v - pivot) + pivot
                self.p[n, "rotation"] = (
                    R.from_matrix(rotation) * R.from_quat(self.p[n, "rotation"])
                ).as_quat()

    def shift(self, delta):
        for (n, kind), v in self.p.items():
            if kind == "translation":
                if n == "Hips":
                    delta_local = np.linalg.solve(
                        self.matrices()[self.parents[n], :3, :3], delta
                    )
                    self.p[n, kind] = v + delta_local
                else:
                    self.p[n, kind] = v + delta

    def roll(self, k):
        # The fork attack tumbles forward, thrusts, then reverses the roll.
        # Angles in degrees from the side views, lengths in game pixels.
        i = min(k, 16 - k, 7)
        pitch = [6, 25, 78, 129, 181, 238, 311, 358][i]
        knee = [24, 43, 89, 120, 128, 134, 115, 72][i]
        thigh = [16, 47, 104, 121, 125, 133, 117, 46][i]
        for side, sign in (("Left", 1), ("Right", -1)):
            up, leg, foot = (side + t for t in ("UpLeg", "Leg", "Foot"))
            down = [sign * 0.14, -1.0, 0.0]
            angle = thigh + sign * (35 if i == 7 else 12 if i < 2 else 4)
            self.aim(up, leg, rot("x", -angle) @ down)
            self.aim(leg, foot, rot("x", knee - angle) @ down)
        twist = [0, 20, 60, 85, 80, 40, 7, 0][i]
        cross = [-0.1, -0.4, -0.95, -2.1, -2.6, -1.6, -0.65, -0.22][i]
        direction = rot("x", twist - pitch) @ np.array([cross, 0.0, 1.0])
        hips = self.matrices()[self.names["Hips"], :3, 3]
        center = hips + self.px * np.array([0, 5 if i < 6 else 9, 17 if i == 7 else 11])
        self.grip("Pole", center, direction)
        self.turn(rot("x", pitch))

    def guard(self, k):
        hips = self.matrices()[self.names["Hips"], :3, 3]
        phase = 2 * np.pi * k / 26
        center = hips + self.px * np.array([-3, -1 + 0.65 * np.sin(phase), 11])
        self.grip("Sword", center, np.array([1.0, -0.47 + 0.1 * np.sin(phase), 0.15]))

    def descend(self, k, tracks):
        if k < 2:
            for n, kind in self.p:
                if "Leg" in n or "Foot" in n:
                    self.p[n, kind] = tracks[n, kind][6].copy()
        yaw = [0, 0, 0, 0, 21, 42, 38, 26, 10, 0, 0, 0][k]
        pitch = [-16, 4, 21, 40, 48, 35, 16, 19, 10, 4, 2, 0][k]
        facing = [0, 0, 6, 23, 56, 94, 119, 145, 168, 180, 180, 180][k]
        self.turn(rot("y", yaw + facing) @ rot("x", pitch) @ rot("y", -facing))


def store(m, clip, tracks, doc, dest):
    """Private accessors retain other actions even if keys were originally shared."""
    binary = bytearray(m.data)
    for channel in clip.channels:
        key = m.nodes[channel.target.node].name, channel.target.path
        sampler = clip.samplers[channel.sampler]
        data = tracks[key]
        old = m.get(sampler.output)
        if np.array_equal(data, old):
            continue
        data[-1] = data[0] if clip.extras["loop"] else data[-2]
        if key[1] == "rotation":
            for k in range(1, len(data)):
                if data[k] @ data[k - 1] < 0:
                    data[k] *= -1
        acc = copy.deepcopy(m.a.accessors[sampler.output])
        view = copy.deepcopy(m.a.bufferViews[acc.bufferView])
        view.byteOffset = len(binary)
        view.byteLength = data.nbytes
        binary.extend(data.tobytes())
        acc.bufferView = len(m.a.bufferViews)
        acc.byteOffset = 0
        if acc.min:
            acc.min = data.min(0).tolist()
        if acc.max:
            acc.max = data.max(0).tolist()
        sampler.output = len(m.a.accessors)
        m.a.bufferViews.append(view)
        m.a.accessors.append(acc)
    save(dest, m, doc, binary)


def fit(name, out):
    action = ACTIONS[name]
    bank = source(name)
    p = json.loads((bank / "manifest.json").read_bytes())["profiles"][0]
    rows = sorted(
        (r for r in p["rows"] if r["action"] == action), key=lambda r: r["direction"]
    )
    if [r["direction"] for r in rows] != list(range(16)):
        raise ValueError(f"{name}: expected 16 directions")
    n = len(rows[0]["frames"])
    if n != {"Special": 26, "ExecutingSword": 16}.get(action, 12) or any(
        len(row["frames"]) != n for row in rows
    ):
        raise ValueError(f"{name}: unexpected pose count")
    target = [[native(bank, p, r, k) for r in rows] for k in range(n)]
    folder = out / "banks" / f"Cast {name}.rhs.d"
    frames = folder / "frames"
    dest = out / "models" / (name + ".glb")
    if dest.exists() or folder.exists():
        raise FileExistsError(name)
    frames.mkdir(parents=True)
    dest.parent.mkdir(exist_ok=True, parents=True)
    m, doc = subset(Path("models") / dest.name, (action,))
    actor = Fast(name, height(name), 2, model=m)
    clip = actor.clips[action]
    tracks = {
        (m.nodes[c.target.node].name, c.target.path): m.get(
            clip.samplers[c.sampler].output
        ).copy()
        for c in clip.channels
    }
    if any(len(values) != n + 1 for values in tracks.values()):
        raise ValueError(f"{name}: expected one key per pose plus the terminal key")
    poses = []
    shifts = []
    before = []
    for k, mat in enumerate(actor.matrices(action, n)):
        before.append(
            [
                iou(a, rendered(f))
                for a, f in zip(target[k], actor.render(mat), strict=True)
            ]
        )
        pose = Pose(m, tracks, 0 if name == "MerryManB" else k, actor.zoom)
        if name == "MerryManB":
            pose.roll(k)
        elif name == "WillScarlet":
            pose.descend(k, tracks)
        else:
            pose.guard(k)
        M = pose.matrices()
        new = np.concatenate([M[m.ids] @ m.inv, M]).astype("f")
        old = [rendered(f) for f in actor.render(new)]
        shifts.append(solve(list(zip(target[k], old, strict=True))) * pose.px)
        poses.append(pose)
    if action == "Special":
        shifts = [np.median(shifts, axis=0)] * n
    for k, pose in enumerate(poses):
        pose.shift(shifts[k])
        for key, data in tracks.items():
            data[k] = pose.p[key]
    store(m, clip, tracks, doc, dest)
    m, _ = subset(dest, (action,))
    final = Fast(name, height(name), 2, model=m)
    after = []
    for k, mat in enumerate(final.matrices(action, n)):
        scores = []
        for d, f in enumerate(final.render(mat)):
            scores.append(iou(target[k][d], rendered(f)))
            raw, w, h, x, y = f
            filename = f"rare-{k}-{d}.png"
            Image.frombytes("RGB", (w, h), raw).save(
                frames / filename, compress_level=1
            )
            rows[d]["path"] = "frames"
            rows[d]["frames"][k].update(
                file=filename, offset_x=p["center_x"] + x, offset_y=p["center_y"] + y
            )
        after.append(scores)
    weights = [f["delay"] + 1 for f in rows[0]["frames"]]
    result = [
        np.average(np.mean(data, axis=1), weights=weights) for data in (before, after)
    ]
    print(name, *result, np.mean(after, axis=1).round(2), flush=True)
    if result[1] <= result[0]:
        raise ValueError("No improvement")
    (folder / "patch.json").write_text(json.dumps({action: rows}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("rare"))
    parser.add_argument("names", nargs="*")
    args = parser.parse_args()
    for name in args.names or ACTIONS:
        fit(name, args.out)
