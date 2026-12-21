"""Hand-held and slung equipment for the campaign infantry."""

import itertools
import re

from equipment import (
    J,
    align,
    ball,
    box,
    g,
    gold,
    np,
    rotate,
    segment,
    steel,
    stick,
    trimesh,
    unit,
    wood,
)

leather = [0.113, 0.047, 0.016]
edge = [0.71, 0.76, 0.81]
iron = [0.12, 0.14, 0.16]
ash = [0.55, 0.31, 0.11]
cord = [0.69, 0.55, 0.31]
ink = [0.023, 0.018, 0.012]
ivory = [0.81, 0.75, 0.6]
livery = [
    [0.16, 0.27, 0.39],
    [0.99, 0.58, 0.02],
    [0.67, 0.116, 0.01],
    [0.64, 0.008, 0.005],
    iron,
    [0.32, 0.42, 0.015],
]


def placed(part, p, rotation=None):
    m, c = part
    if rotation is not None:
        m.vertices = m.vertices @ rotation.T
    m.apply_translation(p)
    return m, c


def plate(xy, z, d, c):
    return trimesh.convex.convex_hull(
        np.array([[x, y, w] for x, y in xy for w in [z, z + d]])
    ), c


def path(points, r, c):
    return [segment(u, v, r, c) for u, v in itertools.pairwise(points)]


def blade(y, length, r):
    sections = [(y, r), (y + 0.86 * length, 0.67 * r), (y + length, 0.0002)]
    pts = [
        [x, h, z]
        for h, w in sections
        for x, z in [(w, 0), (-w, 0), (0, w * 0.35), (0, -w * 0.35)]
    ]
    return trimesh.convex.convex_hull(np.array(pts)), edge


def sword(long, training):
    h = 0.094 if long else 0.06
    return [
        stick(-h, h, 0.011, leather),
        ball(-h, 0.017, gold),
        box(0.148 if long else 0.113, 0.013, 0.017, gold, h),
        blade(h, 0.262 if training else 0.52 if long else 0.4, 0.02 if long else 0.014),
    ]


def pole(kind):
    reach = {
        "Guard A": 0.715,
        "Guard B": 0.54,
        "MerryManB": 0.39,
        "MerryManStaff": 0.55,
    }[kind]
    p = [
        stick(-reach, reach, 0.012, ash),
        stick(-reach, -reach + 0.037, 0.013, iron),
        stick(reach - 0.056, reach, 0.014, iron),
    ]
    if kind == "MerryManStaff":
        return p
    if kind == "MerryManB":
        for s in (-1, 1):
            p += path(
                [
                    [0, 0.39, 0],
                    [0.045 * s, 0.446, 0],
                    [0.051 * s, 0.514, 0],
                    [0.044 * s, 0.629, 0],
                ],
                0.007,
                steel,
            )
    else:
        p += [
            blade(reach, 0.176, 0.022),
            stick(reach - 0.07, reach - 0.059, 0.018, gold),
        ]
        if kind == "Guard A":
            p += [
                plate(
                    [(-0.011, 0.68), (-0.068, 0.625), (-0.057, 0.745), (-0.01, 0.726)],
                    -0.006,
                    0.012,
                    edge,
                ),
                plate(
                    [(0.01, 0.712), (0.074, 0.768), (0.013, 0.68)], -0.005, 0.01, steel
                ),
            ]
    return p


def axe():
    p = [stick(-0.16, 0.39, 0.013, wood), stick(0.305, 0.4, 0.018, gold)]
    for h in (-1, 1):
        p.append(
            plate(
                [
                    (h * x, y)
                    for x, y in [
                        (0.008, 0.33),
                        (0.102, 0.28),
                        (0.121, 0.34),
                        (0.109, 0.43),
                        (0.008, 0.375),
                    ]
                ],
                -0.009,
                0.018,
                steel,
            )
        )
        p += path(
            [[h * 0.102, 0.28, 0], [h * 0.121, 0.34, 0], [h * 0.109, 0.43, 0]],
            0.005,
            edge,
        )
    return p


def club():
    p = [
        stick(-0.087, 0.34, 0.016, wood),
        stick(0.126, 0.344, 0.036, wood),
        ball(0.342, 0.036, wood),
    ]
    for t in (0.167, 0.242, 0.317):
        p += [stick(t - 0.011, t + 0.011, 0.037, iron)]
        for a in range(0, 360, 60):
            p += [placed(ball(0, 0.01, edge), rotate("y", a) @ [0.037, t, 0])]
    return p


def shield(who):
    if who.startswith("Soldier A"):
        key = int(who[-1]) if who[-1].isdigit() else 3
        color = livery[key]
        outline = np.array(
            [
                [-0.169, 0.167],
                [0, 0.214],
                [0.169, 0.167],
                [0.139, -0.086],
                [0, -0.246],
                [-0.139, -0.086],
            ]
        )
        p = [
            plate(outline, 0, 0.026, steel),
            plate(0.91 * outline, 0.026, 0.008, ink if key == 4 else ivory),
        ]
        # Raised lion, with paws, mane, and curled tail.
        for points, r in [
            ([(3, -7), (0, -2), (0, 5), (-3, 9)], 2.8),
            ([(0, 1), (-7, 1), (-9, 3)], 1.35),
            ([(0, 3), (-7, 7), (-8, 11)], 1.25),
            ([(1, -3), (-4, -7), (-9, -7)], 1.5),
            ([(3, -7), (0, -13), (-4, -13)], 1.5),
            ([(3, -5), (8, 0), (6, 7), (9, 9), (9, 6)], 1.2),
        ]:
            p += path([[x * 0.01, y * 0.01, 0.034] for x, y in points], r * 0.01, color)
        p += [
            placed(ball(0, 0.036, color), [-0.02, 0.08, 0.037]),
            placed(box(0.06, 0.029, 0.02, color), [-0.042, 0.079, 0.04]),
        ]
        return p
    r = 0.12 if who == "Trainer" else 0.167
    face = [0.041, 0.055, 0.184] if who == "Scatlock" else wood
    p = [
        placed(stick(0, 0.022, r, steel), [0, 0, 0], rotate("x", 90)),
        placed(stick(0.022, 0.032, r - 0.011, face), [0, 0, 0], rotate("x", 90)),
        placed(ball(0, 0.037, steel), [0, 0, 0.027]),
    ]
    for a in range(0, 360, 45):
        p.append(placed(ball(0, 0.006, gold), rotate("z", a) @ [0, r - 0.023, 0.034]))
    return p


def quiver():
    p = [
        stick(-0.19, 0.137, 0.049, leather),
        stick(0.119, 0.144, 0.051, wood),
        stick(-0.19, -0.17, 0.05, wood),
    ]
    for j in range(5):
        h = 0.247 + j * 0.009
        offset = rotate("y", j * 72) @ [0.032, 0, 0]
        p.extend(
            [
                placed(stick(0.14, h, 0.004, ash), offset),
                placed(
                    box(0.019, 0.065, 0.008, ivory, h - 0.038),
                    offset,
                    rotate("y", j * 39),
                ),
            ]
        )
    return p


def crossbow():
    curve = [[x * 0.272, 0, 0.267 - 0.105 * x * x] for x in np.linspace(-1, 1, 19)]
    return [
        box(0.036, 0.045, 0.53, wood),
        placed(box(0.026, 0.008, 0.49, steel), [0, 0.025, 0]),
        placed(box(0.047, 0.06, 0.085, leather), [0, 0, -0.228]),
        *path(curve, 0.011, ash),
        *path([curve[0], [0, 0.024, -0.093], curve[-1]], 0.0024, cord),
        *path(
            [
                [-0.034, 0, 0.269],
                [-0.037, 0, 0.33],
                [0.037, 0, 0.33],
                [0.034, 0, 0.269],
            ],
            0.007,
            steel,
        ),
    ]


def basis(y, z):
    y = unit(np.array(y, float))
    x = np.cross(y, z)
    if np.linalg.norm(x) < 1e-6:
        return align([0, 1, 0], y)
    x = unit(x)
    return np.stack([x, y, np.cross(x, y)], 1)


class Arsenal:
    def __init__(self, e):
        self.ids = {}
        who = e.who
        self.kind = k = re.sub(r"\d+$", "", who)

        def add(key, parts):
            m = trimesh.util.concatenate([o for o, c in parts])
            rgb = np.vstack([np.tile(c, (len(o.vertices), 1)) for o, c in parts])
            at = g.Attributes(
                POSITION=e.acc(m.vertices * e.height, target=34962),
                NORMAL=e.acc(m.vertex_normals, target=34962),
                COLOR_0=e.acc(rgb, target=34962),
            )
            mat = g.Material(
                name=key,
                pbrMetallicRoughness=g.PbrMetallicRoughness(
                    metallicFactor=0.19, roughnessFactor=0.61
                ),
                doubleSided=True,
            )
            e.doc.materials.append(mat)
            primitive = g.Primitive(
                attributes=at,
                indices=e.acc(m.faces.ravel(), "u2", target=34963),
                material=len(e.doc.materials) - 1,
            )
            e.doc.meshes.append(g.Mesh(name=key, primitives=[primitive]))
            self.ids[key] = len(e.doc.nodes)
            e.doc.scenes[0].nodes.append(len(e.doc.nodes))
            e.doc.nodes.append(
                g.Node(name=key, mesh=len(e.doc.meshes) - 1, scale=[0, 0, 0])
            )

        if k in ("Guard A", "Guard B", "MerryManB", "MerryManStaff"):
            add("Pole", pole(k))
        if k == "Scatlock":
            add("Axe", axe())
        if k == "MerryManC":
            add("Club", club())
        if k in ("Soldier A", "Trainer", "MerryManA", "Scatlock"):
            add("Shield", shield(who))
        if k in (
            "Soldier A",
            "Soldier B",
            "Trainer",
            "Officer",
            "Officier B",
            "Guisbourne",
            "Longchamp",
            "sherif",
            "Sherif",
            "RobinTown",
            "MerryManA",
        ):
            add("Sword", sword(k == "Soldier B", k == "Trainer"))
            if k not in ("Soldier B", "Trainer"):
                add(
                    "Scabbard",
                    [
                        stick(-0.382, 0, 0.018, leather),
                        stick(-0.39, -0.365, 0.019, steel),
                        stick(-0.02, 0, 0.019, gold),
                    ],
                )
        if k == "Crossbowman":
            add("Crossbow", crossbow())
        if k in ("Archer", "MerryManA", "MerryManBow", "RobinTown"):
            add("Quiver", quiver())
            add(
                "Bow",
                path(
                    [[0, t * 0.356, -0.129 * t * t] for t in np.linspace(-1, 1, 25)],
                    0.008,
                    ash,
                )
                + [stick(-0.046, 0.046, 0.01, leather)],
            )
            for key in ("Upper string", "Lower string"):
                add(key, [stick(0, 1, 0.002, cord)])
            add(
                "Arrow",
                [
                    stick(0, 1, 0.0038, ash),
                    blade(0.995, 0.039, 0.01),
                    box(0.015, 0.083, 0.005, ivory, 0.062),
                ],
            )

    def animate(self, e, name, M, poses):
        if not self.ids:
            return
        if any(
            s in name
            for s in (
                "BeingDead",
                "Unconscious",
                "Fallen",
                "BeingCarried",
                "BeingLifted",
                "BeingDropped",
                "BeingTied",
                "WaitingHidden",
            )
        ):
            return
        k, H = self.kind, e.height
        n = len(poses) - 1
        tracks = {key: [] for key in self.ids}
        melee = (
            "Sword" in name
            or "Smalltalk" in name
            or "Menacing" in name
            or name == "Provoking"
        )
        ranged = "Bow" in name
        hands_busy = any(
            s in name
            for s in (
                "Climbing",
                "Corpse",
                "WakingUp",
                "Tying",
                "Drinking",
                "Taking",
                "Rolling",
                "Wriggle",
            )
        )
        alarm = "Alerted" in name or name in ("TransitionCharging", "LeaningOut")
        for i, (R, r, gear) in enumerate(poses):
            t = (0 if i == n and poses[-1] is poses[0] else min(i, n - 1)) / max(
                n - 1, 1
            )

            def point(b, i=i):
                return M[i, e.m.names[b], :3, 3]

            def grip(s):
                p = point(s + "Hand")
                return p + 0.026 * H * unit(p - point(s + "ForeArm"))

            def put(key, p, d, scale=1):
                rot = align([0, 1, 0], d) if np.shape(d) == (3,) else d
                tracks[key].append((p, rot, np.ones(3) * scale))

            Q = R[J["Spine"]]
            back = point("Spine") + H * (Q @ [0, -0.092, -0.131])
            L, D = grip("Left"), grip("Right")
            line = (
                unit(L - D)
                if np.linalg.norm(L - D) > 0.005 * H
                else np.array([0.0, 0.0, 1.0])
            )
            mid = (L + D) * 0.5
            lost = ("Dying" in name or "FallingBack" in name) and t > 0.28
            active = melee and not (
                ("RaisingSword" in name and t < 0.24)
                or ("LoweringSword" in name and t > 0.76)
            )
            if "Pole" in tracks and not lost:
                if hands_busy:
                    put("Pole", back, Q @ [0.72, 1, 0])
                elif k.startswith("Guard") and not (active or alarm):
                    side = D if k == "Guard A" else L
                    travel = "Walking" in name or "Turning" in name
                    d = (
                        [0, 0.93, -0.62]
                        if travel and k == "Guard A"
                        else [0, 0.38, -1]
                        if travel
                        else [0, 0.94, 0.46]
                        if "Running" in name
                        else [0, 1, 0]
                    )
                    put(
                        "Pole",
                        side
                        + H * unit(np.array(d)) * (0.063 if k == "Guard A" else -0.045),
                        basis(d, [1, 0, 0]),
                    )
                else:
                    d = -line if k == "MerryManB" else line
                    put("Pole", mid + 0.057 * H * d, basis(d, [1, 0, 0]))
            if "Shield" in tracks and not lost:
                if hands_busy or ranged or ("Crouch" in name and k == "MerryManA"):
                    put("Shield", back, Q @ rotate("y", 180))
                else:
                    yaw = 3 if "Shield" in name else 22 if active or alarm else 59
                    put(
                        "Shield",
                        L + H * np.array([0.017, 0.006, 0.035]),
                        rotate("y", yaw) @ rotate("z", -7),
                    )
            if "Scabbard" in tracks:
                hip = R[J["Hips"]]
                belt = point("Hips") + H * (hip @ [0.118, 0.012, 0.044])
                sheath = hip @ unit(np.array([-0.11, 0.74, 0.72]))
                put("Scabbard", belt, sheath)
            if set(tracks).intersection(("Club", "Sword", "Axe")) and not lost:
                direction = np.array([-0.12, 0.78, 0.85])
                if isinstance(gear, tuple) and gear[0] == "staff":
                    direction = np.array(gear[1])
                if "Straight" in name or name == "StrikingDownSword":
                    impact = np.sin(np.pi * t) ** 4
                    direction = direction * (1 - impact) + impact * np.array(
                        [0, -0.68 if "Down" in name else 0.02, 1]
                    )
                elif name.startswith(("Waiting", "Walking", "Strafing")):
                    direction = np.array(
                        [-0.08, 1, 0.25 if k in ("MerryManA", "MerryManC") else 1.05]
                    )
                if "Club" in tracks:
                    if hands_busy:
                        put("Club", back, Q @ [0.7, 1, 0])
                    else:
                        put(
                            "Club",
                            D,
                            direction
                            if active
                            else [-0.42, 0.55, -1]
                            if "Walking" in name
                            else [-0.16, 1, 0.03],
                        )
                elif "Axe" in tracks:
                    put(
                        "Axe",
                        D,
                        basis(direction if active else [-0.5, 0.57, -0.86], [0, 0, 1]),
                    )
                elif k == "Soldier B":
                    # The blade emerges from the upper fist in guard, and
                    # from the leading fist during a forward thrust.
                    if i == 0:
                        sword_sign = 1 if line[1] + 0.3 * line[2] >= 0 else -1
                        if "Straight" in name:
                            sword_sign = 1
                    axis = line * sword_sign
                    put(
                        "Sword",
                        mid,
                        axis if np.linalg.norm(D - L) > 0.052 * H else direction,
                    )
                elif active or k == "Trainer":
                    put("Sword", D, direction if active else [0, 0.12, 0.98])
                elif "Scabbard" in tracks:
                    put("Sword", belt + H * 0.059 * sheath, -sheath)
            if "Crossbow" in tracks and not lost:
                if hands_busy:
                    put("Crossbow", back, Q @ rotate("x", -75))
                else:
                    d = (
                        line
                        if line[2] > 0.32 or melee
                        else unit(np.array([0.22, 0.04, 1]))
                    )
                    rot = basis([0, 1, 0], d)
                    rot = align(rot[:, 2], d) @ rot
                    put("Crossbow", mid + 0.028 * H * rot[:, 1], rot)
            if "Bow" in tracks and not lost:
                put(
                    "Quiver",
                    back + H * (Q @ [-0.035, 0.023, 0.013]),
                    Q @ [-0.54, 1, 0.1],
                )
                drawn = False
                if ranged:
                    tipped = "Up" in name or "Leaning" in name
                    d = rotate(
                        "x", 24 if "Leaning" in name else -24 if tipped else 0
                    ) @ [0.0, 1.0, 0.0]
                    drawn = "Aiming" in name or ("Shooting" in name and t < 0.28)
                    if isinstance(gear, tuple) and gear[0] == "bow":
                        d = gear[1]
                        drawn = len(gear) > 2 and gear[2]
                    p, rot = L, basis(d, line if drawn else [0, 0, 1])
                elif (
                    k in ("MerryManA", "RobinTown")
                    or hands_busy
                    or (k == "Archer" and not (alarm or melee or "Running" in name))
                ):
                    p, rot = (
                        back + H * (Q @ [0.024, 0, -0.061]),
                        Q @ basis([0.53, 1, 0], [0, 0, -1]),
                    )
                elif melee:
                    p, rot = mid, basis(line, [0, 1, 0])
                else:
                    p, rot = L, basis([0, 0.27, 1], [0, -1, 0.1])
                put("Bow", p, rot)
                center = D if drawn else p - 0.129 * H * rot[:, 2]
                for h, key in ((1, "Upper string"), (-1, "Lower string")):
                    end = p + H * (h * 0.356 * rot[:, 1] - 0.129 * rot[:, 2])
                    put(
                        key, end, center - end, [1, np.linalg.norm(center - end) / H, 1]
                    )
                if drawn:
                    put("Arrow", D, L - D, [1, np.linalg.norm(L - D) / H + 0.061, 1])
            for seq in tracks.values():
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
