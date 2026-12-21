"""Combine the generated warhorse, rider and fitted movement in one skinned GLB."""

from io import BytesIO
from math import pi, sin
from pathlib import Path

import numpy as np
import pygltflib as g
import trimesh as tr
from PIL import Image, ImageDraw
from scipy.spatial.transform import Rotation

from clips import Export
from gaitfit import load_fit
from riderfit import Rider
from warhorse import Warhorse, aim, rot


def texture(h, r, grade):
    # Both meshes share a texture for the software sprite renderer.
    pic = h.pic.resize((2048, 2048), Image.Resampling.LANCZOS)
    if grade != 3:
        a = np.array(pic, dtype=float)
        red, green, blue = a.transpose(2, 0, 1)
        mask = np.clip((red - 1.6 * green - 14) / 38, 0, 1) * np.clip(
            (red - 1.8 * blue - 10) / 40, 0, 1
        )
        green += mask * (red * (0.78 if grade == 1 else 0.49) - green)
        red += mask * (255 - red) * 0.23
        pic = Image.fromarray(a.clip(0, 255).astype("uint8"))
    atlas = Image.new("RGB", (4096, 2048))
    atlas.paste(pic)
    atlas.paste(r.actor.pic.resize((2048, 2048), Image.Resampling.LANCZOS), (2048, 0))
    draw = ImageDraw.Draw(atlas)
    for i, c in enumerate(["#432817", "#b48643", "#808384", "#35363b"]):
        draw.rectangle((2048 + i * 12, 0, 2059 + i * 12, 11), fill=c)
    out = BytesIO()
    atlas.save(out, "JPEG", quality=96, subsampling=0)
    return out.getvalue()


class Mounted(Export):
    def __init__(self, grade, folder=Path("mount")):
        self.who = f"Knight{grade:02d}"
        self.h = h = Warhorse(folder / "horse/mesh.glb")
        self.r = r = Rider(folder / "rider/rig.glb")
        self.fit = load_fit(folder / "fit/knight.json")
        self.binary = bytearray()
        self.cache = {}
        self.doc = d = g.GLTF2(
            scene=0, scenes=[g.Scene(nodes=[0, 1])], buffers=[g.Buffer()]
        )
        self.joints = {**h.joints, **r.joints}
        self.parents = {**h.parents, **r.parents, "Hips": "Barrel"}
        self.parts = []
        for side in (-1, 1):
            # Thin connected segments from muzzle to fist.
            for k in range(6):
                joint = f"Rein{side}_{k}"
                self.joints[joint] = np.zeros(3)
                self.parents[joint] = "Barrel"
                self.parts.append(
                    (joint, tr.creation.cylinder(0.005, 0.15, sections=6), 0)
                )
        for key in ["Handle", "Chain"]:
            self.joints[key] = np.zeros(3)
        self.parents.update(Handle="RightHand", Chain="Handle")
        self.parts.extend(
            [
                (
                    "Handle",
                    tr.creation.cylinder(0.013, 0.39, sections=10).apply_translation(
                        [0, 0, 0.112]
                    ),
                    0,
                ),
                (
                    "Handle",
                    tr.creation.cylinder(0.018, 0.035, sections=10).apply_translation(
                        [0, 0, 0.305]
                    ),
                    1,
                ),
                (
                    "Handle",
                    tr.creation.icosphere(1, 0.023).apply_translation([0, 0, -0.08]),
                    1,
                ),
                (
                    "Chain",
                    tr.creation.cylinder(0.006, 0.21, sections=6).apply_translation(
                        [0, 0, 0.105]
                    ),
                    3,
                ),
                (
                    "Chain",
                    tr.creation.icosphere(2, 0.048).apply_translation([0, 0, 0.22]),
                    2,
                ),
            ]
        )
        for axis in np.vstack((np.eye(3), -np.eye(3))):
            cone = tr.creation.cone(0.016, 0.043, sections=6)
            cone.apply_transform(tr.geometry.align_vectors([0, 0, 1], axis))
            self.parts.append(
                ("Chain", cone.apply_translation(axis * 0.037 + [0, 0, 0.22]), 2)
            )
        self.ids = {name: i for i, name in enumerate(self.joints)}
        d.nodes = [g.Node(name=self.who, mesh=0, skin=0)] + [
            g.Node(name=name) for name in self.ids
        ]
        for key, parent in self.parents.items():
            if parent:
                d.nodes[self.ids[parent] + 1].children.append(self.ids[key] + 1)
        data = texture(h, r, grade)
        d.bufferViews = [g.BufferView(buffer=0, byteOffset=0, byteLength=len(data))]
        self.binary.extend(data)
        d.images = [g.Image(bufferView=0, mimeType="image/jpeg")]
        d.textures = [g.Texture(source=0)]
        d.materials = [
            g.Material(
                pbrMetallicRoughness=g.PbrMetallicRoughness(
                    baseColorTexture=g.TextureInfo(index=0),
                    metallicFactor=0.06,
                    roughnessFactor=0.67,
                ),
                doubleSided=True,
            )
        ]
        self.mesh()
        bind = self.fit["WaitingUpright"][0]
        xyz, quats = self.local(self.world("WaitingUpright", 0, 0, bind))
        for i, node in enumerate(d.nodes[1:]):
            node.translation = xyz[i].tolist()
            node.rotation = Rotation.from_matrix(quats[i]).as_quat().tolist()

    def mesh(self):
        h, r, d = self.h, self.r, self.doc
        blocks = []
        blocks.append(
            (h.vertices, h.normals, h.faces, h.uv * [0.5, 1], h.indices, h.weights)
        )
        a = r.actor
        normals = a.get(a.a.meshes[0].primitives[0].attributes.NORMAL)
        blocks.append(
            (
                r.vertices,
                normals,
                a.faces,
                a.uv * [0.5, 1] + [0.5, 0],
                r.indices + len(h.joints),
                r.weights,
            )
        )
        for joint, m, c in self.parts:
            n = len(m.vertices)
            v = m.vertices.copy()
            js = np.zeros((n, 4), int)
            js[:, 0] = self.ids[joint]
            w = np.zeros((n, 4))
            w[:, 0] = 1
            if joint.startswith("Rein"):
                js[v[:, 2] > 0, 0] += 1
                v[:, 2] = 0
            uv = np.tile([(2048 + 6 + c * 12) / 4096, 6 / 2048], (n, 1))
            blocks.append((v, m.vertex_normals, m.faces, uv, js, w))
        indices = []
        offset = 0
        for v, _, faces, *_ in blocks:
            indices.append(faces.astype(np.int64) + offset)
            offset += len(v)
        v, n, uv, j, w = [np.vstack([b[i] for b in blocks]) for i in [0, 1, 3, 4, 5]]
        w[w < 1e-6] = 0
        w /= w.sum(axis=1, keepdims=True)
        j[w == 0] = 0
        n /= np.linalg.norm(n, axis=1, keepdims=True)
        attrs = g.Attributes(
            POSITION=self.acc(v, target=34962),
            NORMAL=self.acc(n, target=34962),
            JOINTS_0=self.acc(j, "u2", target=34962),
            WEIGHTS_0=self.acc(w, target=34962),
            TEXCOORD_0=self.acc(uv, target=34962),
        )
        d.meshes = [
            g.Mesh(
                primitives=[
                    g.Primitive(
                        attributes=attrs,
                        indices=self.acc(
                            np.vstack(indices).ravel(), "u4", target=34963
                        ),
                        material=0,
                    )
                ]
            )
        ]
        inv = np.tile(np.eye(4), (len(self.ids), 1, 1))
        inv[:, 3, :3] = -np.array(list(self.joints.values()))
        d.skins = [
            g.Skin(
                skeleton=1,
                joints=list(range(1, len(self.ids) + 1)),
                inverseBindMatrices=self.acc(inv.reshape(-1, 16), kind="MAT4"),
            )
        ]

    def world(self, name, t, u, frame):
        horse = self.h.pose(frame, name, t)
        rider = self.r.pose(
            name, t, u, np.array(frame["seat"]), frame["pitch"], frame["lift"]
        )
        out = {**horse, **rider}
        left = self.r.grip(rider, "Left")
        right = self.r.grip(rider, "Right")
        dropped = abs(rider["Hips"][0][0]) > 0.32
        head, hr = horse["Poll"]
        for side in (-1, 1):
            nose = head + hr @ np.array([side * 0.068, -0.21, 0.12])
            hand = left if not dropped else horse["Barrel"][0] + [0, 0.01, 0.16]
            for k in range(6):
                f = k / 5
                q = (
                    nose * (1 - f)
                    + hand * f
                    + np.array([side * 0.073 * sin(pi * f), -0.07 * sin(pi * f), 0])
                )
                out[f"Rein{side}_{k}"] = (q, np.eye(3))
        strength = sin(pi * u) if "Striking" in name else 0
        direction = np.array([-0.62, 0.68 - strength * 0.96, 0.48 + strength * 0.9])
        handle = aim(np.array([0, 0, 1.0]), direction)
        pivot = right + handle[:, 2] * 0.317
        chain = aim(
            np.array([0, 0, 1.0]), np.array([-0.38, -0.94 + strength, 0.13 + strength])
        )
        if dropped:
            right = np.array([-0.80, 0.03, 0.20])
            handle = rot(0, -0.55, 0)
            pivot = right + handle[:, 2] * 0.317
            chain = rot(-0.12, -0.9, 0)
        out["Handle"] = (right, handle)
        out["Chain"] = (pivot, chain)
        yaw = rot(y=frame["yaw"])
        return {key: (yaw @ p, yaw @ r) for key, (p, r) in out.items()}

    def local(self, world):
        xyz = []
        rotations = []
        for name in self.ids:
            p, r = world[name]
            parent = self.parents[name]
            if parent:
                origin, axis = world[parent]
                p = axis.T @ (p - origin)
                r = axis.T @ r
            xyz.append(p)
            rotations.append(r)
        return np.array(xyz), np.array(rotations)

    def action(self, row):
        name = row["action"]
        f = row["frames"]
        n = len(f)
        loop = (
            name.startswith(("Walking", "Waiting", "Running", "Strafing", "BeingDead"))
            and "Random" not in name
        )
        frames = self.fit[name]
        if len(frames) != n:
            raise ValueError(f"Pose count mismatch for {name}")
        keys = [
            self.local(self.world(name, i / n, i / max(1, n - 1), frame))
            for i, frame in enumerate(frames)
        ]
        keys.append(keys[0 if loop else -1])
        self.clip = g.Animation(
            name=name,
            extras={
                "actionId": row["action_id"],
                "actionDone": row["action_done"],
                "loop": loop,
                "frames": [[x["delay"], x["distance"], x["sound_id"]] for x in f],
            },
        )
        self.time = self.acc(np.r_[0, np.cumsum([x["delay"] + 1 for x in f])] / 25)
        for values, key in zip(
            zip(*keys, strict=True), ["translation", "rotation"], strict=True
        ):
            arr = np.array(values)
            if not np.isfinite(arr).all():
                raise ValueError(f"Nonfinite {key} in {name}")
            for i in range(len(self.ids)):
                self.append(i + 1, key, arr[:, i])
        self.doc.animations.append(self.clip)
