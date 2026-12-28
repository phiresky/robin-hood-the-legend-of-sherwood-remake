"""Replace the segmented Archer bow after packing the uniform variants."""

import argparse
from pathlib import Path

import numpy as np

from carryfit import subset
from repair_cast import save


def bow(ash, leather, radius=0.019, taper=0.12):
    """Sweep one closed surface along the original limb and string anchors."""
    # Sections on either side of the leather winding and tip nocks.
    positive = np.array(
        [
            0.025,
            0.060,
            0.076,
            0.084,
            0.093,
            0.13,
            0.19,
            0.25,
            0.31,
            0.37,
            0.43,
            0.49,
            0.55,
            0.60,
            0.623,
            0.356 * 1.78,
        ]
    )
    y = np.r_[-positive[::-1], positive]
    t = y / (0.356 * 1.78)
    r = radius * (1 - taper * abs(t) ** 1.5)
    r[abs(y) < 0.09] = 0.0178
    r[abs(y) == 0.623] *= 1.08
    z = -0.129 * 1.78 * t * t
    z[abs(y) < 0.09] = 0
    slope = np.gradient(z, y)
    slope[abs(y) < 0.09] = 0
    angle = np.arange(16) * np.pi / 8
    X = np.outer(r, np.cos(angle))
    Z = np.outer(r / np.hypot(slope, 1), np.sin(angle))
    V = np.stack([X, y[:, None] - slope[:, None] * Z, z[:, None] + Z], axis=-1).reshape(
        -1, 3
    )
    V = np.vstack([V, [0, y[0], z[0]], [0, y[-1], z[-1]]])
    faces = []
    for i in range(16):
        j = (i + 1) % 16
        faces.extend([[512, i, j], [513, 496 + j, 496 + i]])
        for k in range(31):
            a, b = k * 16 + i, k * 16 + j
            faces.extend([[a, a + 16, b], [b, a + 16, b + 16]])
    F = np.array(faces)
    N = np.zeros_like(V)
    A, B, C = V[F].transpose(1, 0, 2)
    cross = np.cross(B - A, C - A)
    cross /= np.linalg.norm(cross, axis=1, keepdims=True)
    for i in range(3):
        np.add.at(N, F[:, i], cross)
    N /= np.linalg.norm(N, axis=1, keepdims=True)
    color = np.tile(ash, (len(V), 1))
    color[:-2].reshape(len(y), 16, 3)[abs(y) < 0.09] = leather
    return V, N, color, F


def replace(src, dst):
    if src.resolve() == dst.resolve():
        raise ValueError("Provide a separate output")
    a, d = subset(src, ("AimingWithBow",))
    data = bytearray(a.data)
    p = a.a.meshes[a.nodes[a.names["Bow"]].mesh].primitives[0]
    colors = a.get(p.attributes.COLOR_0)
    if colors.shape != (562, 3) or len(np.unique(colors, axis=0)) != 2:
        raise ValueError("Expected the segmented ash bow and leather handle")
    for attr, values in zip(
        (p.attributes.POSITION, p.attributes.NORMAL, p.attributes.COLOR_0, p.indices),
        bow(colors[0], colors[-1]),
        strict=True,
    ):
        acc = d["accessors"][attr]
        buf = d["bufferViews"][acc["bufferView"]]
        start = buf.get("byteOffset", 0) + acc.get("byteOffset", 0)
        old = a.get(attr)
        v = np.asarray(values, dtype=old.dtype).reshape(-1, old.shape[1])
        if (
            v.nbytes > old.nbytes
            or buf.get("byteStride")
            or acc.get("byteOffset", 0) + v.nbytes > buf["byteLength"]
            or not np.isfinite(v).all()
        ):
            raise ValueError("Expected contiguous bow mesh buffers")
        data[start : start + v.nbytes] = v.tobytes()
        acc.update(count=len(v), min=v.min(0).tolist(), max=v.max(0).tolist())
    save(dst, d, data)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    args = p.parse_args()
    replace(args.src, args.dst)
