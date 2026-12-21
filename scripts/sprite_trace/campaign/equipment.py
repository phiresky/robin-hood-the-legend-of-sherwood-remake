import itertools

import pygltflib as g
import trimesh

from common import J, align, np, rotate, unit

steel = [0.36, 0.40, 0.45]
wood = [0.32, 0.154, 0.055]
gold = [0.57, 0.29, 0.056]
red = [0.46, 0.019, 0.012]


def stick(y0, y1, r, c):
    return trimesh.creation.cylinder(
        r, segment=[[0, y0, 0], [0, y1, 0]], sections=16
    ), c


def ball(y, r, c):
    m = trimesh.creation.icosphere(subdivisions=2, radius=r)
    m.apply_translation([0, y, 0])
    return m, c


def box(x, y, z, c, dy=0):
    m = trimesh.creation.box(extents=[x, y, z])
    m.apply_translation([0, dy, 0])
    return m, c


def segment(p, q, r, col):
    return trimesh.creation.cylinder(r, segment=[p, q], sections=10), col


def spiked(y):
    out = [ball(y, 0.032, steel)]
    for direction in trimesh.creation.icosphere(subdivisions=0).vertices:
        m = trimesh.creation.cone(0.008, 0.022, sections=6)
        m.vertices = (
            m.vertices @ align([0, 0, 1], direction).T + direction * 0.026 + [0, y, 0]
        )
        out.append((m, steel))
    return out


class Equipment:
    def __init__(self, e):
        self.who = e.who
        self.ids = {}

        def mesh(key, parts):
            mm = trimesh.util.concatenate([o for o, c in parts])
            c = np.vstack([np.tile(c, (len(o.vertices), 1)) for o, c in parts])
            at = g.Attributes(
                POSITION=e.acc(mm.vertices * e.height, target=34962),
                NORMAL=e.acc(mm.vertex_normals, target=34962),
                COLOR_0=e.acc(c, target=34962),
            )
            e.doc.materials.append(
                g.Material(
                    name=key,
                    pbrMetallicRoughness=g.PbrMetallicRoughness(
                        metallicFactor=0.15, roughnessFactor=0.67
                    ),
                    doubleSided=True,
                )
            )
            e.doc.meshes.append(
                g.Mesh(
                    name=key,
                    primitives=[
                        g.Primitive(
                            attributes=at,
                            indices=e.acc(mm.faces.ravel(), "u2", target=34963),
                            material=len(e.doc.materials) - 1,
                        )
                    ],
                )
            )
            self.ids[key] = len(e.doc.nodes)
            e.doc.scenes[0].nodes.append(len(e.doc.nodes))
            e.doc.nodes.append(
                g.Node(name=key, mesh=len(e.doc.meshes) - 1, scale=[0, 0, 0])
            )

        if self.who in ("LittleJohn", "RobinHood"):
            if self.who == "RobinHood":
                e.doc.meshes[0].primitives.pop(1)
            mesh(
                "Staff",
                [stick(-0.58, 0.58, 0.012, wood)]
                + [
                    stick(t - 0.005, t + 0.005, 0.013, gold)
                    for t in [-0.57, -0.2, 0.2, 0.57]
                ],
            )
        if self.who == "WillScarlet":
            mesh(
                "Flail",
                [stick(-0.058, 0.226, 0.011, wood), stick(0.214, 0.231, 0.013, gold)],
            )
            mesh("Chain", [stick(0, 0.154, 0.004, steel), *spiked(0.154)])
            outline = np.array(
                [
                    [-0.145, 0.2],
                    [0, 0.224],
                    [0.145, 0.2],
                    [0.137, -0.074],
                    [0, -0.224],
                    [-0.137, -0.074],
                ]
            )

            def shield(scale, z):
                return trimesh.convex.convex_hull(
                    np.vstack(
                        [
                            np.c_[outline * scale, np.zeros(6) + z + h]
                            for h in [0, 0.013]
                        ]
                    )
                )

            # Three gold shapes are visible in the sprite. Approximate the
            # fine detail with raised petals above the red face.
            def badge(x, y):
                petals = []
                for angle in (-50, 0, 50):
                    leaf = trimesh.creation.icosphere(subdivisions=1)
                    leaf.vertices = (
                        leaf.vertices * [0.023, 0.045, 0.004] + [0, 0.025, 0]
                    ) @ rotate("z", angle).T + [x, y, 0.029]
                    petals.append(leaf)
                petals.append(
                    trimesh.creation.box(
                        extents=[0.076, 0.013, 0.006]
                    ).apply_translation([x, y - 0.01, 0.03])
                )
                return trimesh.util.concatenate(petals), [0.96, 0.46, 0.045]

            mesh(
                "Shield",
                [
                    (shield(1, 0), gold),
                    (shield(0.937, 0.0135), red),
                    badge(-0.066, 0.055),
                    badge(0.066, 0.055),
                    badge(0, -0.121),
                ],
            )
        if self.who == "LadyMarian":
            blade = trimesh.convex.convex_hull(
                np.array(
                    [
                        [-0.013, 0.05, 0],
                        [0.013, 0.05, 0],
                        [0, 0.05, 0.005],
                        [0, 0.05, -0.005],
                        [-0.009, 0.357, 0],
                        [0.009, 0.357, 0],
                        [0, 0.356, 0.004],
                        [0, 0.356, -0.004],
                        [0, 0.404, 0],
                    ]
                )
            )
            mesh(
                "Sword",
                [
                    (blade, steel),
                    stick(-0.05, 0.05, 0.009, wood),
                    box(0.105, 0.012, 0.014, gold, 0.043),
                    ball(-0.05, 0.014, gold),
                ],
            )
        if self.who == "Friar Tuck":
            mesh("Mace", [stick(-0.07, 0.186, 0.012, wood), *spiked(0.185)])
        if self.who == "Stuteley":
            mesh(
                "Hatchet",
                [
                    stick(-0.09, 0.164, 0.01, wood),
                    box(0.104, 0.048, 0.019, steel, 0.14),
                ],
            )
        if self.who in ("LadyMarian", "RobinHood"):
            curve = [[0, t * 0.34, t * t * -0.13] for t in np.linspace(-1, 1, 29)]
            mesh(
                "Bow",
                [segment(u, v, 0.008, wood) for u, v in itertools.pairwise(curve)],
            )
            for key in ("Top string", "Bottom string"):
                mesh(key, [stick(0, 1, 0.0018, [0.6, 0.47, 0.29])])

    def animate(self, e, name, M, poses):
        H = e.height
        who = self.who
        tracks = {k: [] for k in self.ids}
        n = len(poses) - 1
        for i, (R, r, gear) in enumerate(poses):
            k = i if i < n else 0 if poses[-1] is poses[0] else n - 1

            def grip(side, i=i):
                w = M[i, e.m.names[side + "Hand"], :3, 3]
                return (
                    w + unit(w - M[i, e.m.names[side + "ForeArm"], :3, 3]) * 0.028 * H
                )

            def put(key, pos, vec, scale=1):
                rot = align([0, 1, 0], vec) if np.shape(vec) == (3,) else vec
                tracks[key].append((pos, rot, np.ones(3) * scale))

            Q = R[J["Spine"]]
            back = M[i, e.m.names["Spine"], :3, 3]
            active = isinstance(gear, tuple) and gear[0] == "staff"
            dead = any(
                s in name
                for s in ["Dying", "Dead", "Fallen", "Unconscious", "BeingCarried"]
            )
            if "Staff" in tracks and not dead:
                from john import staff_block

                if who == "LittleJohn" and staff_block(name, k) is not None:
                    right, left = grip("Right"), grip("Left")
                    put("Staff", (right + left) / 2, left - right)
                elif active:
                    tip = gear[2] if len(gear) > 2 else 0.4
                    put(
                        "Staff",
                        grip("Right") + unit(gear[1]) * (tip - 0.58) * H,
                        gear[1],
                    )
                elif name == "UsingLever" and 1 <= k <= 14:
                    from john import lever_axis

                    put("Staff", grip("Right"), lever_axis(k))
                else:
                    pos = back + H * (Q @ [0.004, -0.124, -0.124])
                    put(
                        "Staff",
                        pos,
                        Q
                        @ unit(
                            np.array(
                                [1, 0.08, 0] if "Corpse" in name else [0.53, 1, 0.062]
                            )
                        ),
                    )
            if who == "WillScarlet" and not dead:
                from will import flail

                side, d, c = flail(name, k, n)
                hand = grip(side)
                put("Flail", hand, d)
                put("Chain", hand + 0.226 * H * d, c)
                if "Shield" in name:
                    put("Shield", grip("Left") + [0.025, 0, 0.03], rotate("y", 18))
                else:
                    put(
                        "Shield",
                        # Viewed from behind the point hangs down to the right.
                        # Pitch the rim toward the shoulders, clear of the belt.
                        back + H * (Q @ [-0.013, -0.115, -0.122]),
                        Q @ rotate("y", 180) @ rotate("x", -10) @ rotate("z", 30),
                    )
            if active and who in ["LadyMarian", "Stuteley", "Friar Tuck"] and not dead:
                put(
                    {
                        "LadyMarian": "Sword",
                        "Stuteley": "Hatchet",
                        "Friar Tuck": "Mace",
                    }[who],
                    grip("Right"),
                    gear[1],
                )
            if "Bow" in tracks and isinstance(gear, tuple) and gear[0] == "bow":
                p = grip("Left")
                d = unit(gear[1])
                q = grip("Right")
                up = p - q if len(gear) > 2 and gear[2] else np.array([0.0, 0.0, 1.0])
                ex = unit(np.cross(d, up))
                ez = unit(np.cross(ex, d))
                put("Bow", p, np.stack([ex, d, ez], 1))
                for sign, label in [(1, "Top string"), (-1, "Bottom string")]:
                    end = p + H * (sign * 0.34 * d - 0.13 * ez)
                    v = (q if len(gear) > 2 and gear[2] else p - 0.13 * H * ez) - end
                    put(label, end, v, [1, np.linalg.norm(v) / H, 1])
            for key, seq in tracks.items():
                if len(seq) == i:
                    seq.append(None)
        for key, seq in tracks.items():
            shown = [i for i, t in enumerate(seq) if t is not None]
            if not shown:
                continue
            for i, t in enumerate(seq):
                if t is None:
                    seq[i] = (
                        *seq[min(shown, key=lambda j: abs(i - j))][:2],
                        np.zeros(3),
                    )
            for part, values in zip(("translation", "rotation", "scale"), zip(*seq)):
                e.append(self.ids[key], part, np.array(values))
