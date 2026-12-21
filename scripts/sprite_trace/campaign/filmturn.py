"""Render a moving turntable for RobinHood or Knight03."""

import argparse

import numpy as np
from PIL import Image

from render import Model

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("bank", choices=["RobinHood", "Knight03"])
n = parser.parse_args().bank
m = Model(n, 1280)
act = "WalkingUpright" if n == "RobinHood" else "RunningUpright"
ticks = np.cumsum([f[0] + 1 for f in m.clips[act].extras["frames"]])
for i in range(150):
    a = i / 149
    k = np.searchsorted(ticks, i % ticks[-1], side="right")
    m.pose(act, k)
    args = (
        15 + 360 * (3 * a * a - 2 * a * a * a),
        9,
        ((3.75 - 2.37 * min(1, a * 2.35) ** 0.7) if n == "RobinHood" else 1.10) / m.H,
        0.51 + 0.29 * (1 - min(1, a * 2.35) ** 0.7) if n == "RobinHood" else 0.5,
    )
    im = m.show(*args)
    mask = m.show(*args, 1).getchannel(3).point(lambda v: v // 2)
    base = Image.new("RGB", im.size, (23, 39, 39))
    base.paste((3, 8, 7), (0, 0, 1280, 1280), mask)
    base.paste(im, (0, 0), im)
    base.save("film/turn" + n + f"{i:03}.jpg", quality=96)
