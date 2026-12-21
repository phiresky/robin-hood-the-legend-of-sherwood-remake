"""Mounted guard and animated rider."""

import io
from math import cos, pi, sin

import numpy as np
import trimesh as tr
from PIL import Image
from scipy.spatial.transform import Rotation

from clips import Export, g
from horse import horse

tau = pi * 2


def rot(x=0, y=0, z=0):
    return Rotation.from_euler("xyz", [x, y, z]).as_matrix()


def at(p):
    return np.array(p, float)


class Knight(Export):
    def __init__(self, id):
        self.who = f"Knight{id:02d}"
        self.doc = g.GLTF2(
            scene=0, scenes=[g.Scene(nodes=[0, 1])], buffers=[g.Buffer()]
        )
        self.binary = bytearray()
        self.cache = {}
        self.names = {}
        self.p = {}
        self.blocks = []
        self.hoof = {}
        self.doc.nodes.append(g.Node(name=self.who, mesh=0, skin=0))
        self.pal, parts = horse()
        cloth = ["edb116", "de700e", "ab0c10"][id - 1]
        self.pal.update(
            cloth=cloth,
            pad=cloth,
            silk=cloth,
            trim="ffcf53",
            braid="a15c18",
            iron="535050",
            steel="a5a4a0" if id < 3 else "74777b",
            shine="ddded9",
            shade="6a6766",
            black="171518",
            crimson="812119",
            ivory="e6d7bd",
        )
        self.pal["bay"] = "63311e" if id < 3 else "39231d"
        self.bone("Destrier", (0, 1.10, 0), None)
        for key, p, v, faces, tags in parts:

            def conv(q):
                return np.array([q[0], q[2], -q[1] * 1.12])

            v = np.array(list(map(conv, v)))
            parent = "Destrier"
            if key == "body and saddle":
                joint = "Destrier"
            elif key == "tail":
                joint = "Switch"
            elif key == "head":
                joint = "Poll"
            else:
                stem = ("Near" if p[0] < 0 else "Far") + (
                    "Fore" if p[1] < 0 else "Hind"
                )
                if key == "cannon":
                    parent = stem
                    joint = stem + "Shin"
                else:
                    joint = stem
            if joint != "Destrier":
                self.bone(joint, conv(p), parent)
            for mat in dict.fromkeys(tags):
                c = mat
                if (
                    key == "body and saddle"
                    and mat in ["bay", "chestnut", "mane", "tuft"]
                    or key == "head"
                    and mat in ["bay", "mane"]
                ):
                    c = "cloth"
                if key == "head" and mat == "tack":
                    c = "trim"
                f = np.array(
                    [
                        [face[0], face[i], face[i + 1]]
                        for face, m in zip(faces, tags)
                        if m == mat
                        for i in range(1, len(face) - 1)
                    ]
                )
                q = tr.Trimesh(v, f, process=False)
                q.remove_unreferenced_vertices()
                if key == "cannon" and mat == "hoof":
                    self.hoof[joint] = q.vertices.copy()
                if key in ["shoulder", "thigh"]:
                    top = q.triangles_center[:, 1] > 0.8
                    for mask, label in [(top, "cloth"), (~top, c)]:
                        self.add(
                            joint, label, q.submesh([mask], append=True, repair=False)
                        )
                else:
                    self.add(joint, c, q)
        self.barding()
        self.rider()
        self.make_skin()

    def bone(self, key, p, parent="Destrier"):
        self.names[key] = len(self.doc.nodes)
        self.p[key] = at(p)
        if parent:
            self.doc.nodes[self.names[parent]].children.append(self.names[key])
        self.doc.nodes.append(
            g.Node(name=key, translation=(at(p) - self.p.get(parent, 0)).tolist())
        )

    def add(self, b, c, q):
        self.blocks.append((self.names[b] - 1, c, q))

    def ball(self, b, c, p, r):
        q = tr.creation.icosphere(subdivisions=2 if np.max(r) > 0.065 else 1)
        q.vertices = q.vertices * r + p
        self.add(b, c, q)

    def rod(self, b, c, p, t, r):
        self.add(b, c, tr.creation.cylinder(radius=r, segment=[p, t], sections=10))

    def lathe(self, b, c, rows, n=24):
        v = []
        f = []
        for k, (x, y, z, rx, rz) in enumerate(rows):
            for j in range(n):
                a = tau * j / n
                v.append([x + rx * cos(a), y, z + rz * sin(a)])
                if k:
                    a = (k - 1) * n + j
                    d = (k - 1) * n + (j + 1) % n
                    f.extend([(a, a + n, d), (d, a + n, d + n)])
        for i in range(1, n - 1):
            f.extend([(0, i, i + 1), (-n, -n + i + 1, -n + i)])
        self.add(b, c, tr.Trimesh(v, np.asarray(f) % len(v), process=False))

    def barding(self):
        b = "Destrier"

        def edge(a, h):
            return np.array(
                [
                    0.37 * np.sign(cos(a)) * abs(cos(a)) ** 0.61,
                    h + 0.023 * cos(a * 8),
                    1.03 * np.sign(sin(a)) * abs(sin(a)) ** 0.78,
                ]
            )

        for i in range(32):
            a = tau * i / 32
            d = tau * (i + 1) / 32
            for c, h, u, w, l in [
                ("cloth", 0.82, 1.19, 1, 0.87),
                ("braid", 0.804, 0.874, 1.01, 1.01),
                ("trim", 0.824, 0.851, 1.02, 1.02),
                ("cloth", 0.64, 0.81, 1.06, 1.01),
                ("trim", 0.63, 0.67, 1.07, 1.06),
            ]:
                k = 0.014 if h < 0.8 else 0
                v = [
                    edge(t, y) * [r, 1, r]
                    for t, y, r in [(a + k, h, w), (d - k, h, w), (d, u, l), (a, u, l)]
                ]
                self.add(b, c, tr.Trimesh(v, [[0, 3, 2], [0, 2, 1]], process=False))
            q = edge(a, 0.735) * [1.055, 1, 1.055]
            self.ball(b, "trim", q, 0.02)
        for s in (-1, 1):
            for i in range(7):
                z = 0.47 + 0.12 * i
                x = s * (0.355 - 0.013 * i)
                y = 1.12 + 0.05 * i
                self.rod(
                    b, "trim", (x, y, z), (x - s * 0.013, y + 0.05, z + 0.12), 0.016
                )
            for i in range(5):
                self.ball(
                    b,
                    "trim",
                    (s * (0.263 - 0.034 * i), 1.34 + 0.055 * i, 0.84 + 0.142 * i),
                    0.024,
                )
            self.bone("Rein" + str(s), (s * 0.25, 1.45, 0.94))
            self.rod(
                "Rein" + str(s),
                "tack",
                (s * 0.23, 1.77, 0.40),
                (s * 0.25, 1.45, 0.94),
                0.014,
            )
            self.rod(b, "trim", (s * 0.25, 1.45, 0.94), (s * 0.116, 1.61, 1.50), 0.013)

    def rider(self):
        self.bone("Seat", (0, 1.60, 0))
        self.bone("Cuirass", (0, 1.66, 0), "Seat")
        self.bone("Helm", (0, 2.095, 0.024), "Cuirass")
        b = "Cuirass"
        self.ball("Seat", "tack", (0, 1.61, 0), (0.214, 0.142, 0.156))

        def rings(b, c, rows):
            self.lathe(b, c, [(0, y, z, w, d) for y, w, d, z in rows])

        rings(
            b,
            "steel",
            [
                (1.61, 0.189, 0.146, 0),
                (1.72, 0.167, 0.141, 0),
                (1.80, 0.185, 0.157, 0),
                (1.93, 0.232, 0.185, 0.018),
                (2.01, 0.22, 0.141, 0.02),
                (2.073, 0.115, 0.1, 0.018),
            ],
        )
        for i in range(3):
            rings(
                b,
                "shade",
                [
                    (1.618 + i * 0.05, 0.205 - i * 0.009, 0.161, 0),
                    (1.67 + i * 0.05, 0.179 - i * 0.008, 0.146, 0),
                ],
            )
        rings(b, "tack", [(1.73, 0.195, 0.16, 0), (1.775, 0.18, 0.16, 0)])
        self.ball(b, "brass", (0, 1.75, 0.163), (0.051, 0.035, 0.012))
        rings(
            b,
            "shade",
            [
                (2.025, 0.185, 0.161, 0.018),
                (2.055, 0.16, 0.135, 0.02),
                (2.16, 0.112, 0.105, 0.02),
            ],
        )
        h = "Helm"
        rings(
            h,
            "steel",
            [
                (2.096, 0.098, 0.116, 0.032),
                (2.155, 0.135, 0.159, 0.035),
                (2.25, 0.148, 0.158, 0.024),
                (2.33, 0.142, 0.144, 0.012),
                (2.39, 0.102, 0.107, 0),
                (2.424, 0.032, 0.041, 0.002),
            ],
        )
        rings(h, "black", [(2.214, 0.151, 0.166, 0.03), (2.249, 0.153, 0.17, 0.03)])
        rings(h, "shine", [(2.245, 0.158, 0.187, 0.035), (2.266, 0.151, 0.164, 0.03)])
        rings(
            h,
            "shade",
            [
                (2.105, 0.115, 0.118, 0.053),
                (2.18, 0.153, 0.169, 0.052),
                (2.217, 0.154, 0.174, 0.046),
            ],
        )
        self.rod(h, "shine", (0, 2.112, 0.172), (0, 2.215, 0.218), 0.009)
        for s in (-1, 1):
            self.ball(h, "brass", (s * 0.151, 2.215, 0.019), 0.023)
            for j in range(4):
                self.rod(
                    h,
                    "black",
                    (s * (0.026 + 0.024 * j), 2.156, 0.21 - 0.003 * j * j),
                    (s * (0.026 + 0.024 * j), 2.197, 0.22 - 0.003 * j * j),
                    0.006,
                )
            leg = "Seat"
            x = s * 0.39
            self.rod(leg, "shade", (s * 0.121, 1.61, 0), (x, 1.303, 0.244), 0.105)
            self.rod(leg, "steel", (s * 0.24, 1.503, 0.10), (x, 1.32, 0.24), 0.108)
            self.ball(leg, "shine", (x, 1.31, 0.24), (0.107, 0.112, 0.121))
            self.lathe(
                leg,
                "steel",
                [
                    (x, 0.94, 0.06, 0.062, 0.066),
                    (x, 1.085, 0.108, 0.086, 0.102),
                    (x, 1.211, 0.175, 0.094, 0.1),
                    (x, 1.32, 0.23, 0.076, 0.085),
                ],
            )
            self.ball(leg, "shade", (x, 0.934, 0.146), (0.075, 0.067, 0.175))
            self.ball(leg, "steel", (x, 0.93, 0.236), (0.078, 0.055, 0.113))
            side = "Left" if s > 0 else "Right"
            arm = side + "Pauldron"
            hand = side + "Gauntlet"
            p = (s * 0.218, 1.99, 0.013)
            q = (s * 0.307, 1.744, 0.112)
            r = (s * 0.228, 1.77, 0.399)
            self.bone(arm, p, b)
            self.bone(hand, q, arm)
            self.rod(arm, "iron", p, q, 0.077)
            self.ball(arm, "steel", p, (0.134, 0.115, 0.143))
            for j in range(3):
                x = s * (0.233 + 0.019 * j)
                y = 1.926 - 0.042 * j
                z = 0.036 + 0.013 * j
                self.lathe(
                    arm,
                    "steel" if j != 1 else "shade",
                    [
                        (x, y, z, 0.119 - j * 0.006, 0.126 - j * 0.007),
                        (x, y + 0.065, z, 0.101 - j * 0.006, 0.109 - j * 0.007),
                    ],
                )
            self.ball(hand, "shade", q, 0.096)
            self.rod(hand, "steel", q, r, 0.072)
            self.ball(hand, "iron", r, 0.079)
            self.rod(
                hand, "brass", at(r) + [0, 0, -0.074], at(r) + [0, 0, -0.054], 0.083
            )
        self.bone("Haft", (-0.228, 1.77, 0.399), "RightGauntlet")
        self.rod("Haft", "tack", (-0.228, 1.77, 0.263), (-0.228, 1.77, 0.784), 0.024)
        for z in [0.26, 0.47, 0.77]:
            self.ball("Haft", "brass", (-0.228, 1.77, z), 0.034)
        self.bone("Chain", (-0.228, 1.77, 0.784), "Haft")
        for i in range(8):
            self.ball(
                "Chain",
                "steel",
                (-0.228, 1.77, 0.796 + 0.031 * i),
                (0.012, 0.012, 0.023),
            )
        p = (-0.228, 1.77, 1.063)
        self.ball("Chain", "shade", p, 0.078)
        for axis in np.vstack((np.eye(3), -np.eye(3))):
            self.rod("Chain", "shine", p, p + axis * 0.107, 0.02)

    def make_skin(self):
        d = self.doc
        j, c, meshes = zip(*self.blocks)
        count = [len(q.vertices) for q in meshes]
        q = tr.util.concatenate(meshes)
        n = len(q.vertices)
        joint = np.zeros((n, 4), "u2")
        joint[:, 0] = np.repeat(j, count)
        weight = np.zeros((n, 4))
        weight[:, 0] = 1
        palette = list(self.pal)
        tex = np.zeros((512, 512, 3), "u1")
        for i, name in enumerate(palette):
            rgb = np.array(list(bytes.fromhex(self.pal[name])))
            tex[i // 8 * 64 : i // 8 * 64 + 64, i % 8 * 64 : i % 8 * 64 + 64] = np.clip(
                rgb * np.linspace(0.48, 1.28, 64)[:, None, None], 0, 255
            )
        uv = np.repeat(
            [
                [(palette.index(t) % 8 + 0.5) / 8, (palette.index(t) // 8 + 0.5) / 8]
                for t in c
            ],
            count,
            axis=0,
        )
        y = q.vertices[:, 1]
        fac = np.repeat(
            [0 if t not in ("cloth", "pad", "steel", "shade") else 1 for t in c], count
        )
        uv[:, 1] += (
            0.032 * fac * np.clip((y - 1.23) * 2.5, -1, 0)
            + 0.017 * fac * q.vertex_normals[:, 1]
        )
        buf = io.BytesIO()
        Image.fromarray(tex).save(buf, "PNG")
        d.bufferViews = [
            g.BufferView(buffer=0, byteOffset=0, byteLength=len(buf.getvalue()))
        ]
        self.binary.extend(buf.getvalue())
        d.images = [g.Image(bufferView=0, mimeType="image/png")]
        d.textures = [g.Texture(source=0)]
        d.materials = [
            g.Material(
                pbrMetallicRoughness=g.PbrMetallicRoughness(
                    baseColorTexture=g.TextureInfo(index=0),
                    metallicFactor=0.22,
                    roughnessFactor=0.48,
                ),
                doubleSided=True,
            )
        ]
        attrs = g.Attributes(
            POSITION=self.acc(q.vertices, target=34962),
            NORMAL=self.acc(q.vertex_normals, target=34962),
            JOINTS_0=self.acc(joint, "u2", target=34962),
            WEIGHTS_0=self.acc(weight, target=34962),
            TEXCOORD_0=self.acc(uv, target=34962),
        )
        d.meshes = [
            g.Mesh(
                primitives=[
                    g.Primitive(
                        attributes=attrs,
                        indices=self.acc(q.faces.ravel(), "u4", target=34963),
                        material=0,
                    )
                ]
            )
        ]
        inv = np.tile(np.eye(4), (len(self.names), 1, 1))
        inv[:, 3, :3] = -np.array(list(self.p.values()))
        d.skins = [
            g.Skin(
                skeleton=1,
                joints=list(self.names.values()),
                inverseBindMatrices=self.acc(inv.reshape(-1, 16), kind="MAT4"),
            )
        ]

    def motion(self, name, t, u):
        run = "Running" in name or "Charging" in name
        walk = "Walking" in name or "Strafing" in name or "Turning" in name
        hit = "Striking" in name or "Executing" in name
        die = "Dying" in name
        dead = "BeingDead" in name
        fighting = (
            "Sword" in name or hit or "Parry" in name or "Menac" in name
        ) and not dead
        fall = (
            "FallingBack" in name or "BeingUnconscious" in name or "StandingUp" in name
        )
        phase = tau * t * (3 if run else 1) * (-1 if "Backwards" in name else 1)
        wave = sin(phase)
        swell = sin(pi * u)
        gait = 1.0 if run or walk else 0
        if name.startswith("Transition") and gait:
            if name.endswith(
                ("RunningUpright", "RunningAlerted", "WalkingUpright", "WalkingAlerted")
            ):
                gait = u
            elif "Charging" not in name:
                gait = 1 - u
        tilt = 0.56 if hit else 0.36 if fighting else 0
        if die:
            tilt = 0.68 * sin(pi * min(1, u / 0.62))
        if "Raising" in name:
            tilt *= u
        if "Lowering" in name:
            tilt *= 1 - u
        if fall:
            tilt = 0.14
        tilt += 0.049 * wave if run else 0.016 * wave
        bob = (0.09 * wave + 0.038 if run else 0.026 * cos(phase * 2) - 0.018) * gait
        lift = 0.57 * sin(max(0, tilt)) + 0.014 * wave + bob
        body = rot(-tilt, 0.25 if fighting else 0, 0)
        R = {
            "Destrier": body,
            "Switch": rot(
                (0.9 if run else 0.22) + 2.35 * tilt + 0.142 * wave,
                0,
                0.15 * cos(phase),
            ),
            "Poll": rot(
                0.1 + 0.08 * wave + (0.16 * wave if run else 0) + (0.30 if dead else 0),
                0.04 * cos(phase),
            ),
        }
        T = {"Destrier": at([0, 1.10 + lift, -0.21 * tilt])}
        for near in (False, True):
            for front in (False, True):
                stem = ("Near" if near else "Far") + ("Fore" if front else "Hind")
                phi = (
                    phase
                    + (0 if near else (0.85 if run else pi))
                    + (0 if front else (pi if run else pi / 2))
                )
                swing = (0.63 if run else 0.35) * sin(phi) * gait
                bend = (0.98 if front else -0.83) * max(0, -cos(phi)) ** 2 * gait
                if front:
                    swing -= tilt * (1.55 if near else 0.64)
                    bend += tilt * 1.41
                else:
                    swing += tilt * 0.92
                    bend -= tilt * 0.25
                R[stem] = rot(swing)
                R[stem + "Shin"] = rot(bend)
        lean = 0.06 + 0.07 * wave if run else 0.037 + 0.02 * wave
        if "Bored" in name:
            lean += 0.2 + 0.11 * wave
        if "Hit" in name or "Stunned" in name:
            lean -= swell * 0.56
        if "Extracting" in name:
            lean += 0.28 * swell
        if fall:
            lean -= 0.72 * (
                1 - u if "Standing" in name else u if "Falling" in name else 1
            )
        if die:
            lean += 0.77 * swell
        s = 1 if "Left" in name else -1
        turn = s * (0.88 * cos(pi * u) if hit else 0.18 if fighting else 0)
        if "Looking" in name:
            turn = s * 0.34 * swell
        R["Seat"] = rot()
        R["Cuirass"] = rot(lean + tilt * 0.96, turn, 0.13 * s * swell if hit else 0)
        R["Helm"] = rot(
            -lean * 0.48, -turn * 0.61 + (s * swell * 0.99 if "Looking" in name else 0)
        )
        drop = np.clip((u - 0.51) / 0.49, 0, 1) if die else 1 if dead else 0
        T["Seat"] = at([0, 0.50 + 0.014 * wave, 0])
        if drop:
            T["Seat"] += at([-0.78 * min(1, drop * 2), -1.42 * drop * drop, 0.04])
            R["Seat"] = rot(0, 0.84 * drop, drop * 1.58)
        for side in [-1, 1]:
            R["Rein" + str(side)] = rot(-drop * 0.58)
        R["LeftPauldron"] = rot(
            -0.17 * wave if run else -0.08, -0.16 if fighting else 0
        )
        R["LeftGauntlet"] = rot(-0.2 if run else -0.04 * wave)
        raise_arm = (
            1.72 * swell
            if hit
            else 0.94
            if "Parry" in name or "Menac" in name
            else 0.2
            if fighting
            else 0
        )
        if "Straight" in name or "Low" in name:
            raise_arm *= 0.50
        R["RightPauldron"] = rot(
            -raise_arm - 0.08 * wave, -0.14, -0.19 - 0.49 * raise_arm
        )
        R["RightGauntlet"] = rot(0.68 * raise_arm + 0.38, -0.16)
        R["Haft"] = rot(-0.53 - 0.48 * raise_arm, -0.18)
        R["Chain"] = rot(1.63 - 0.48 * wave - (1.63 * swell if hit else 0), 0.27 * wave)

        def sole(shin, v):
            leg = shin[:-4]
            knee = (
                self.p[leg] - self.p["Destrier"] + R[leg] @ (self.p[shin] - self.p[leg])
            )
            return (body @ knee)[1] + (
                (v - self.p[shin]) @ (body @ R[leg] @ R[shin])[1]
            ).min()

        T["Destrier"][1] = -min(sole(shin, v) for shin, v in self.hoof.items()) + (
            0.089 * max(0, wave) * gait if run else 0
        )
        if drop:
            T["Seat"][1] += drop * (1.1 - T["Destrier"][1] + 0.123)
        return R, T

    def action(self, row):
        name = row["action"]
        f = row["frames"]
        n = len(f)
        loop = (
            name.startswith(("Walking", "Waiting", "Running", "Strafing", "BeingDead"))
            and "Random" not in name
        )
        keys = [self.motion(name, i / n, i / max(1, n - 1)) for i in range(n)]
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
        for j, key in enumerate(("rotation", "translation")):
            for b in keys[0][j]:
                self.append(self.names[b], key, np.array([k[j][b] for k in keys]))
        self.doc.animations.append(self.clip)
