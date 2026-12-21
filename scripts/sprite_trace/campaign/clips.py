import importlib
import json
from pathlib import Path

import pygltflib as g
from scipy.spatial.transform import Rotation

from common import J, a, align, bind, mix, np
from library import actors, baseclips
from roster import source
from skin import Actor

shared = baseclips()


def pose(who, name, k, n):
    if name in shared:
        series = shared[name]
        idx = (len(series) - 1) * k / max(n - 1, 1)
        l = int(idx)
        original = series[round(idx)]
        base = mix(series[l][:2], series[min(len(series) - 1, l + 1)][:2], idx - l)
        gear = original[2]
    else:
        base = None
        gear = "none"
    custom = (
        importlib.import_module(actors[who]).pose(name, k, n, base)
        if actors[who]
        else None
    )
    R, root = custom if custom is not None else base
    return R, root, gear


def getrows(who):
    rows = json.loads((source(who) / "manifest.json").read_bytes())["profiles"][0][
        "rows"
    ]
    return [r for r in rows if r["direction"] == 0]


class Export:
    def __init__(self, who, path):
        self.who = who
        self.m = m = Actor(str(path))
        self.doc = m.a
        self.doc.animations = []
        self.binary = bytearray(m.data)
        self.parent = {c: i for i, node in enumerate(m.nodes) for c in node.children}
        self.hip = m.names["Hips"]
        self.b = b = m.transforms()
        vs = m.skin(b)
        self.height = np.ptp(vs[:, 1])
        self.low = vs[:, 1].min()
        self.corrections = {}
        for side in ["Left", "Right"]:
            for j, k in [
                ("Arm", "ForeArm"),
                ("ForeArm", "Hand"),
                ("UpLeg", "Leg"),
                ("Leg", "Foot"),
            ]:
                target = b[m.names[side + k], :3, 3] - b[m.names[side + j], :3, 3]
                canon = bind[J[side + k]] - bind[J[side + j]]
                self.corrections[side + j] = align(target, canon)
            self.corrections[side + "Hand"] = self.corrections[side + "ForeArm"]
        self.ground = np.arange(len(vs))[::4]
        self.ground = np.union1d(
            self.ground, np.where(vs[:, 1] < self.low + 0.13 * self.height)[0]
        )
        self.cache = {}

    def acc(self, arr, dtype="f4", kind=None, target=None):
        ar = np.ascontiguousarray(arr, dtype=dtype)
        key = (kind, target, ar.shape, dtype, ar.tobytes())
        if key in self.cache:
            return self.cache[key]
        self.binary.extend(bytes((-len(self.binary)) % 4))
        self.doc.bufferViews.append(
            g.BufferView(
                buffer=0,
                byteOffset=len(self.binary),
                byteLength=ar.nbytes,
                target=target,
            )
        )
        self.binary.extend(ar.tobytes())
        if not kind:
            kind = "SCALAR" if ar.ndim == 1 else "VEC" + str(ar.shape[1])
        ac = g.Accessor(
            bufferView=len(self.doc.bufferViews) - 1,
            componentType={"f4": 5126, "u2": 5123, "u4": 5125}[dtype],
            count=len(ar),
            type=kind,
        )
        if kind == "SCALAR" or target == 34962:
            ac.min = np.atleast_1d(ar.min(0)).tolist()
            ac.max = np.atleast_1d(ar.max(0)).tolist()
        self.doc.accessors.append(ac)
        self.cache[key] = len(self.doc.accessors) - 1
        return self.cache[key]

    def append(self, j, key, arr):
        if key == "rotation":
            arr = Rotation.from_matrix(arr).as_quat()
            for k in range(1, len(arr)):
                if arr[k] @ arr[k - 1] < 0:
                    arr[k] *= -1
        clip = self.clip
        clip.channels.append(
            g.AnimationChannel(
                sampler=len(clip.samplers),
                target=g.AnimationChannelTarget(node=j, path=key),
            )
        )
        clip.samplers.append(
            g.AnimationSampler(
                input=self.time, output=self.acc(arr), interpolation="LINEAR"
            )
        )

    def frames(self, name, poses):
        m = self.m
        hip = self.hip
        b = self.b
        H = self.height
        M = np.tile(b, (len(poses), 1, 1, 1))
        R = np.array([p[0] for p in poses])
        r = np.array([p[1] for p in poses])
        for key, j in m.names.items():
            if key in J and j in m.ids:
                M[:, j, :3, :3] = (
                    R[:, J[key]] @ self.corrections.get(key, np.eye(3)) @ b[j, :3, :3]
                )
        M[:, hip, :3, 3] = b[hip, :3, 3] + (r - bind[a.hip]) * H

        def visit(i):
            for j in m.nodes[i].children:
                M[:, j, :3, 3] = (
                    M[:, i, :3, 3] + M[:, i, :3, :3] @ m.nodes[j].translation
                )
                visit(j)

        visit(hip)
        if self.who == "LittleJohn":
            from john import PARRY_LIFT, fit_staff, staff_block

            for index, mat in enumerate(M):
                block = staff_block(name, min(index, len(M) - 2))
                if block is not None:
                    fit_staff(self, mat, block)
        if not any(
            w in name
            for w in [
                "Climbing",
                "Shoulders",
                "Jumping",
                "FallingInHole",
                "BeingCarried",
                "BeingLifted",
                "BeingDropped",
            ]
        ):
            idx = self.ground
            for k, mat in enumerate(M):
                W = (mat[m.ids] @ m.inv)[:, 1, :].astype("f")
                y = np.einsum("vij,vi,vj->v", W[m.j[idx]], m.w[idx], m.coords[idx])
                offset = self.low - y.min()
                if self.who == "LittleJohn" and name == "ParryingLowSword":
                    offset += H * PARRY_LIFT[min(k, len(M) - 2)]
                if "Running" in name and offset < 0:
                    offset = 0
                M[k, m.ids, 1, 3] += offset
        return M

    def action(self, row, pose_fn=pose):
        name = row["action"]
        m = self.m
        n = len(row["frames"])
        times = np.r_[0, np.cumsum([f["delay"] + 1 for f in row["frames"]])] / 25
        poses = [pose_fn(self.who, name, k, n) for k in range(n)]
        loop = (
            name.startswith(
                (
                    "Walking",
                    "Waiting",
                    "Running",
                    "Strafing",
                    "ClimbingLadder",
                    "ClimbingWall",
                )
            )
            and "Random" not in name
        )
        poses.append(poses[0 if loop else -1])
        M = self.frames(name, poses)
        if not np.isfinite(M).all():
            raise ValueError(name)
        self.clip = g.Animation(
            name=name,
            extras={
                "actionId": row["action_id"],
                "actionDone": row["action_done"],
                "loop": loop,
                "frames": [
                    [f["delay"], f["distance"], f["sound_id"]] for f in row["frames"]
                ],
            },
        )
        self.time = self.acc(times)
        for j in m.ids:
            T = np.linalg.inv(M[:, self.parent[j]]) @ M[:, j]
            self.append(j, "rotation", T[:, :3, :3])
            if j == self.hip:
                self.append(j, "translation", T[:, :3, 3])
        if hasattr(self, "equipment"):
            self.equipment.animate(self, name, M, poses)
        self.doc.animations.append(self.clip)

    def export(self, output):
        dest = Path(output) / (self.who + ".glb")
        dest.parent.mkdir(parents=True, exist_ok=True)
        self.doc.buffers[0].byteLength = len(self.binary)
        self.doc.set_binary_blob(bytes(self.binary))
        self.doc.save_binary(str(dest))
        print(dest, len(self.doc.animations), dest.stat().st_size, flush=True)
