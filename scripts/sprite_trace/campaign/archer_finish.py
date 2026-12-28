"""Calibrate archer gear vertex colors from visible surfaces in native views."""

import argparse
from pathlib import Path

import numpy as np

from arsenal import cord, ivory, leather, wood
from carryfit import subset
from repair_cast import save


def tint(src, dst):
    if src.resolve() == dst.resolve():
        raise ValueError("Use a separate destination")
    a, d = subset(src, ("",))
    binary = bytearray(a.data)
    # Apply display-space gains to linear vertex colors. The two string
    # halves share a gain so the nock stays continuous.
    for name, colors in {
        "Quiver": [
            (leather, (0.48, 0.72, 1.10)),
            (wood, (0.45, 0.65, 0.88)),
            (ivory, (0.76, 0.73, 0.6)),
        ],
        "Bow": [(leather, (1.33, 1.36, 1.4))],
        "Upper string": [(cord, (0.83, 0.83, 0.88))],
        "Lower string": [(cord, (0.83, 0.83, 0.88))],
    }.items():
        (pr,) = a.a.meshes[a.nodes[a.names[name]].mesh].primitives
        attr = pr.attributes.COLOR_0
        values = a.get(attr).copy()
        for col, gain in colors:
            mask = np.isclose(values, col).all(1)
            if not mask.any():
                raise ValueError(name)
            values[mask] *= np.power(gain, 2.2)
        acc = d["accessors"][attr]
        v = d["bufferViews"][acc["bufferView"]]
        start = acc.get("byteOffset", 0) + v.get("byteOffset", 0)
        if (
            values.dtype != np.float32
            or v.get("byteStride", 12) != 12
            or acc.get("byteOffset", 0) + values.nbytes > v["byteLength"]
        ):
            raise ValueError(f"{name}: expected contiguous float32 RGB")
        binary[start : start + values.nbytes] = values.tobytes()
        acc.update(min=values.min(0).tolist(), max=values.max(0).tolist())
    dst.parent.mkdir(parents=True, exist_ok=True)
    save(dst, d, binary)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    args = p.parse_args()
    tint(args.src, args.dst)
