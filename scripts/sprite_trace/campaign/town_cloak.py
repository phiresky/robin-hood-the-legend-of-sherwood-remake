"""Shape the hood, pleats and collar against RobinTown's 16-view sprites."""

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import arm_pose
from carryfit import subset
from halberd import prop_scale
from repair_cast import refit, save
from stock_playback import world_matrices

# Two silhouette fits on seven overlapping bands along the cloth.
# Each row holds XYZ displacement and changes in half-width and depth
# for a radius of ten. Units throughout are 1/32 of a metre.
BANDS = {
    "Open cape": [
        [
            [-0.04648, -2.03051, -2.19847, 0.98751, -2.75],
            [-1.2309, -2.76351, 1.26126, -2.75, -2.35892],
            [-0.13838, -2.76351, 1.02083, 0.34113, 1.3378],
            [0.33409, -2.54026, -0.16147, -0.58851, -0.31286],
            [-0.23163, -2.76351, 2.53038, -0.38981, 1.44732],
            [-0.35583, -0.27846, 1.49455, -0.75788, -0.39519],
            [-2.68724, 2.76351, -2.76351, -1.00884, -1.49409],
        ],
        [
            [-0.0331, 1.50271, -0.55232, 0.41307, -1.3634],
            [-0.01147, -2.76351, 0.06146, -0.53316, 0.75212],
            [-0.42745, -2.00945, -0.0522, 0.59489, 0.03279],
            [0.74807, 2.13102, 0.16201, -0.9532, 0.11999],
            [-0.96982, 2.76351, 1.61263, 1.27431, 1.37251],
            [-2.76351, 2.76351, 2.76351, -0.48284, -2.29612],
            [-2.76351, 2.14086, 2.76351, -1.85308, -2.34911],
        ],
    ],
    "Fastened cape": [
        [
            [-0.86462, -2.45866, -0.63098, -0.16462, -1.89423],
            [-2.21042, -2.76351, 2.47494, -1.39656, 0.21204],
            [-1.22849, -2.76351, 1.80742, -0.88659, 0.31285],
            [-0.95504, -0.94929, 1.04045, -0.27991, -0.90362],
            [-0.65281, 0.10106, 2.34627, -1.10956, -0.30964],
            [-0.854, 2.26261, 0.35263, -2.1253, -2.75],
            [-1.26874, 2.76351, -1.34035, 0.73009, -1.94108],
        ],
        [
            [0.29414, 1.41459, -0.77559, -0.05157, -1.20312],
            [-0.38488, -2.76351, 0.62651, 0.30524, 0.39372],
            [0.16207, -2.76351, -0.11128, -0.44503, 0.30697],
            [-0.26589, -0.96007, -0.05367, 0.31478, -0.39307],
            [-0.35899, 0.17147, 0.73181, 0.01414, 0.36365],
            [1.19899, 0.51768, 0.62906, -2.75, -0.6447],
            [0.76387, 0.3207, 0.2678, -1.89267, -0.60922],
        ],
    ],
}


def displace(v, name, stage):
    h = (v[:, 1] - v[:, 1].min()) / np.ptp(v[:, 1])
    weights = np.exp(-0.5 * ((h[:, None] * 6 - np.arange(7)) / 0.83) ** 2)
    shift = (weights / weights.sum(1, keepdims=True)) @ BANDS[name][stage]
    delta = shift[:, :3].copy()
    delta[:, [0, 2]] += v[:, [0, 2]] * shift[:, 3:] / 10
    if stage:
        delta *= np.clip((41 - v[:, 1] * 31.843575 / 32) / 11, 0, 1)[:, None]
    return v + delta


def write(a, d, data, p, v):
    f = a.get(p.indices).reshape(-1, 3)
    normal = np.zeros_like(v)
    A, B, C = v[f].transpose(1, 0, 2)
    np.add.at(normal, f, np.cross(B - A, C - A)[:, None])
    normal /= np.linalg.norm(normal, axis=1, keepdims=True)
    for attr, values in ((p.attributes.POSITION, v), (p.attributes.NORMAL, normal)):
        acc = d["accessors"][attr]
        buf = d["bufferViews"][acc["bufferView"]]
        start = buf.get("byteOffset", 0) + acc.get("byteOffset", 0)
        val = values.astype("<f4")
        assert val.nbytes == buf["byteLength"]
        data[start : start + val.nbytes] = val.tobytes()
        acc.update(min=val.min(0).tolist(), max=val.max(0).tolist())


def shape(name, v):
    if len(v) != (22 * 41 if name == "Town hood" else 44 * 65):
        raise ValueError(f"{name} has unexpected topology")
    if name != "Town hood":
        vfit = displace(v, name, 0)
    x, y, z = v.T
    if name == "Town hood":
        levels = [-4, -1, 1, 3, 5, 7, 9, 10, 12, 14, 15, 15.5]
        x -= np.interp(y, [8, 12, 14, 16], [0, 1.5, 2.3, 1.9])
        x *= np.interp(
            y,
            levels,
            [1.36, 1.56, 1.60, 1.5, 1.2, 1.19, 1.32, 1.31, 1.17, 1.1, 1.0, 1.0],
        )
        x += np.interp(
            y,
            levels,
            [-0.65, -0.65, -0.65, -0.65, -0.25, 0, 0, 0.2, 1.7, 2.8, 3.0, 3.1],
        )
        z *= np.interp(
            y, levels, [1.23, 1.26, 1.23, 1.22, 1.08, 1.15, 1.19, 1.12, 1, 1, 0.95, 1]
        )
        z += np.interp(y, levels, [0, 0, 0, 0, 0, 0.25, 0.5, 0.5, 0.25, 0, 0, 0])
        y += np.interp(y, [-4, 0, 4, 7, 11, 15.5], [1.0, 1.0, 0.75, 0, 0, 0.65])
    else:
        # Form a continuous collar under the hood.
        q = np.clip((y - 28) / 8, 0, 1)
        x -= q * 0.6
        x *= np.interp(y, [0, 22, 32, 39, 42, 44], [0.99, 0.97, 1.0, 1.005, 1.07, 1.3])
        z *= np.interp(y, [0, 20, 32, 39, 42, 44], [1.0, 1.0, 1.0, 1.03, 1.07, 1.13])
        y += np.interp(y, [0, 10, 30, 39, 44], [1.3, 0.6, 0, 0.1, 0.4])
    if name != "Town hood":

        factor = np.interp(
            y, [0, 20, 30, 35, 39, 44], [0.98, 0.97, 0.72, 0.56, 0.14, 0.12]
        )
        v += (vfit - v) * factor[:, None]
        upper = np.exp(-(((y - 33) / 4) ** 2))
        if name == "Fastened cape":
            x -= upper * 0.9
            x *= 1 + 0.055 * upper
        else:
            z -= np.exp(-(((y - 33) / 9) ** 2)) * 1.25
            rear = np.clip(-z / 7, 0, 1) * np.exp(-(((y - 38) / 6) ** 2))
            z -= rear * 2.15
            x *= 1 + rear * 0.085
            x -= np.clip(-x / 6, 0, 1) * np.exp(-(((y - 39) / 4) ** 2)) * 1.25
            z -= rear * np.clip(-x / 6, 0, 1) * 1.1
            x += np.exp(-(((y - 36) / 7) ** 2)) * 0.3
    else:
        # Let the collar cover the neck as the head dips.
        x *= np.interp(
            y,
            [-3, 1, 3, 5, 7, 9, 12, 16],
            [0.99, 0.99, 0.96, 0.93, 0.91, 1.0, 1.0, 0.98],
        )
        z *= np.interp(
            y,
            [-3, 1, 3, 5, 7, 9, 12, 16],
            [0.99, 0.98, 0.91, 0.85, 0.96, 1.05, 0.94, 0.87],
        )
        z -= np.clip(-z / 7, 0, 1) * np.exp(-(((y + 1) / 2.75) ** 2)) * 1.65
        y += np.interp(y, [-3, 1, 4, 8, 12, 16], [0.45, 0.28, 0.18, 0, 0, 0])
        x *= 1 + 0.1 * np.exp(-(((y - 2.0) / 3) ** 2)) * np.clip(z / 8, 0, 1)
        z -= np.clip(z / 8, 0, 1) * np.exp(-(((y - 5) / 2) ** 2)) * 0.7
        u = np.tile(np.linspace(-1, 1, 41), 22)
        front = np.maximum(0, (np.abs(u) - 0.58) / 0.42)
        edge = front**2 * np.interp(
            y, [-3, 0, 2, 6, 8, 10, 12], [0, 0.12, 0.87, 1.0, 0.88, 0.18, 0]
        )
        x -= np.sign(u) * edge * 1.98
        z -= edge * 1.95
        y += edge * 0.85
        y -= 1.75 * front**2 * np.exp(-(((y + 3) / 2) ** 2))
        x += np.exp(-(((y - 4) / 4) ** 2)) * np.clip(-x / 8, 0, 1) * 1.5
        x += 0.45 * np.exp(-(((y - 5) / 6) ** 2))
    if name == "Fastened cape":
        pad = np.exp(-(((y - 39) / 3.2) ** 2)) * np.clip((-x - 3) / 5, 0, 1)
        x -= 1.55 * pad
        y += 1.35 * pad
        z *= 1 + 0.14 * pad
    if name == "Open cape":
        right = np.clip(-x / 7, 0, 1)
        z += right * np.clip(-z / 7, 0, 1) * np.exp(-(((y - 37) / 6) ** 2)) * 6.8
        x += right * np.exp(-(((y - 39) / 6) ** 2)) * 5.5
        y -= np.exp(-(((y - 38) / 6) ** 2)) * right * 3.2

    # Keep the second fit away from the raised collar and the face.
    start = v.copy()
    if name != "Town hood":
        v = displace(v, name, 1)
    y0 = start[:, 1]
    if name == "Town hood":
        v = start.copy()
    elif name == "Fastened cape":
        v = start + (v - start) * np.clip((27 - y0) / 12, 0, 0.7)[:, None]
    else:
        v = start + (v - start) * np.clip((39 - y0) / 8, 0, 0.9)[:, None]
    x, y, z = v.T
    if name == "Town hood":
        tuck = np.clip((5 - y) / 6, 0, 1)
        x *= 1 - 0.32 * tuck
        z *= 1 - 0.27 * tuck
    if name == "Fastened cape":
        h = np.tile(np.linspace(0.8, 43.8, 44)[:, None], (1, 65)).ravel()
        t = np.tile(np.linspace(0, 1, 65), 44)
        angle = 0.01 + t * (2 * np.pi - 0.02)
        wave = np.cos(9 * angle + h * 0.23) + 0.6 * np.cos(17 * angle - h * 0.35)
        mix = np.clip((h - 22) / 9, 0, 1)
        levels = [27, 33, 36, 39, 41, 42, 43.8]
        radius = np.interp(h, levels, [12, 12.25, 12.5, 12.65, 12.15, 11.3, 7.8])
        depth = np.interp(h, levels, [8.5, 8.75, 9.3, 9.5, 8.7, 8.0, 6.4])
        x += mix * ((radius + 0.17 * wave) * np.sin(angle) - 1.2 - x)
        z += mix * ((depth + 0.17 * wave) * np.cos(angle) + 0.35 - z)
        y += mix * (
            h
            + 1.95
            + 0.19 * wave
            + 2.32 * np.abs(np.sin(angle))
            - 1.4 * np.maximum(0, np.cos(angle)) ** 6
            - y
        )

    return v


def cloak(src, dst, base):
    a, d = subset(src, ("",))
    px = prop_scale(a, src.stem)
    bind = a.transforms()
    data = bytearray(a.data)
    names = {
        c.name for c in a.a.animations if "Anonymous" in c.name or "Cape" in c.name
    }
    for name in ("Town hood", "Open cape", "Fastened cape"):
        p = a.a.meshes[a.nodes[a.names[name]].mesh].primitives[0]
        v = shape(name, a.get(p.attributes.POSITION).copy() * 32)
        write(a, d, data, p, v / 32)
    save(base, d, data)

    def step(b, c, a, tr, orig):
        n = len(c.extras["frames"])
        w = world_matrices(a, tr)
        tr["Head", "translation"] = np.tile(
            np.array(a.nodes[a.names["Head"]].translation), (n + 1, 1)
        )
        tr["Town hood", "rotation"] = np.tile([0.0, 0.0, 0.0, 1.0], (n + 1, 1))
        for k in range(n):
            if not tr["Town hood", "scale"][k].any():
                continue
            p = w[k, a.names["Head"], :3, 3].copy()
            shift = np.array([0.1, -1.7, -0.3]) / px
            if ("Open cape", "scale") in tr and tr["Open cape", "scale"][k].any():
                shift[0] += 1.45 / px
            tr["Head", "translation"][k] += np.linalg.solve(
                w[k, a.names["neck"], :3, :3], shift
            )
            tr["Town hood", "translation"][k] = (
                p + shift + np.array([0.4, -0.36, 0.1]) / px
            )
            # Relative to the neck orientation in WaitingCape.
            angle = (
                Rotation.from_matrix(w[k, a.names["Head"], :3, :3] * 100)
                * Rotation.from_matrix(
                    [
                        [0.99558, 0.08029, 0.04858],
                        [-0.07249, 0.98676, -0.14511],
                        [-0.05960, 0.14095, 0.98822],
                    ]
                ).inv()
            )
            tr["Town hood", "rotation"][k] = Rotation.from_rotvec(
                0.75 * angle.as_rotvec()
            ).as_quat()
            if ("Fastened cape", "scale") in tr and tr["Fastened cape", "scale"][
                k
            ].any():
                for side, f in [("Left", 1), ("Right", -1)]:
                    q = arm_pose(
                        a,
                        w[k],
                        bind,
                        1.78,
                        side,
                        np.array([3.5 * f - 1, 25, 4.2]) / px,
                        np.array([0.17 * f, 0, -1.0]),
                    )
                    for (node, kind), m in q.items():
                        tr[a.nodes[node].name, kind][k] = Rotation.from_matrix(
                            m
                        ).as_quat()
                if c.name in (
                    "TransitionUnequipBowAnonymous",
                    "TransitionEquipBowAnonymous",
                ):
                    name = "LeftForeArm", "rotation"
                    wrist = "LeftHand", "rotation"
                    axis = np.array(a.nodes[a.names["LeftHand"]].translation)
                    axis /= np.linalg.norm(axis)
                    start = Rotation.from_quat(tr[name][k])
                    goal = Rotation.from_quat(tr[name][k - 1 if k else 1])
                    v = (start.inv() * goal).as_quat()
                    x = v[:3] @ axis
                    twist = Rotation.from_rotvec(
                        axis
                        * np.clip(
                            2 * np.arctan2(np.sign(v[3]) * x, abs(v[3])), -1.05, 1.05
                        )
                    )
                    tr[name][k] = (start * twist).as_quat()
                    tr[wrist][k] = (
                        twist.inv() * Rotation.from_quat(tr[wrist][k])
                    ).as_quat()

    refit(base, dst, only=names, hook=step)
