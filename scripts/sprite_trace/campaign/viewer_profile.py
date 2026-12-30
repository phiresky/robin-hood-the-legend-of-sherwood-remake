"""Pack measured sprite settings for the single-file viewer.

Run from output/cast with the input directories used by scale_gallery.
The file contains only lighting, projection and color parameters.
"""

import argparse
import base64
import json
from pathlib import Path

import numpy as np
from fastbake import _gains
from pixel_cast import read, transform
from renderer_profile import expand


def color_table(light, lookup):
    """Sample the offline curve at all possible byte values, including ties."""
    grade = transform(light, lookup)
    if grade is None:
        return None
    ramp = np.repeat(np.arange(256, dtype="u1"), 3)
    raw, *_ = grade((ramp.tobytes(), 256, 1, 0, 0))
    if len(raw) != 768 or 0 in raw[3::3]:
        raise ValueError("Invalid color table or reserved red value")
    return base64.b64encode(raw).decode("ascii")


def settings(name, colors, profiles):
    light = read(colors, name, "light")
    if light["style"] not in ("calibrated", "sharp"):
        raise ValueError(f"{name} needs a supported lighting preset")
    source = json.loads((profiles / "profiles" / (name + ".json")).read_bytes())
    p = expand(source["shadow"], light["style"])
    lut = read(colors, name, "surface")["lighting"]["lut"]
    edge = json.loads((profiles / "edge" / (name + ".json")).read_bytes())["coeff"]
    if edge is not None and np.shape(edge) != (3, 6):
        raise ValueError(f"Expected three edge responses for {name}")
    return {
        "camera": [p.pitch, p.shift_x, p.shift_y, p.rotated, p.mip_bias, p.coverage],
        "light": [p.azimuth, p.elevation, p.fill, p.edge],
        "shadow": [
            p.dx,
            p.dz,
            p.dilation,
            p.width,
            p.depth,
            p.offset,
            p.shadow_coverage,
        ],
        "gain": _gains()[name] if light["style"] == "calibrated" else None,
        "table": color_table(light, lut),
        "rim": edge,
    }


def write(colors, profiles, path):
    lines = []
    for name in sorted(_gains()):
        row = json.dumps(
            settings(name, colors, profiles), separators=(",", ":"), allow_nan=False
        )
        lines.append("  " + json.dumps(name) + ": " + row)
    path.write_text("{\n" + ",\n".join(lines) + "\n}\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("colors", type=Path)
    parser.add_argument("profiles", type=Path)
    parser.add_argument("path", type=Path)
    write(**vars(parser.parse_args()))
