"""Render the six playable characters walking, running and guarding."""

import os
import subprocess as sp

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from render import Model, names

labels = [
    "Friar Tuck",
    "Little John",
    "Lady Marian",
    "Stuteley",
    "Will Scarlet",
    "Robin Hood",
]
font = ImageFont.truetype(
    os.path.join(
        os.environ.get("CAST_FONTS", "/usr/share/fonts/noto"), "NotoSans-Regular.ttf"
    ),
    36,
)
small = ImageFont.truetype(
    os.path.join(
        os.environ.get("CAST_FONTS", "/usr/share/fonts/noto"), "NotoSans-Regular.ttf"
    ),
    25,
)
proc = sp.Popen(
    [
        "ffmpeg",
        "-v",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        "1920x1080",
        "-r",
        "25",
        "-i",
        "-",
        "-c:v",
        "libx264",
        "-threads",
        "3",
        "-preset",
        "veryfast",
        "-crf",
        "15",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        "Cast.mp4",
    ],
    stdin=sp.PIPE,
)
for p in (0, 3):
    models = [Model(who, 960) for who in names[p : p + 3]]
    for action, title, angle, n in [
        ("WalkingUpright", "WALK", 15, 100),
        ("RunningUpright", "RUN", 90, 75),
        ("WaitingSword", "GUARD", 28, 75),
    ]:
        print(p, action, flush=True)
        base = Image.new("RGB", (1920, 1080), "#1a2729")
        d = ImageDraw.Draw(base)
        d.text((70, 52), "CAMPAIGN    /    " + title, font=small, fill="#d3b885")
        for j, m in enumerate(models):
            d.text(
                (320 + j * 640, 980),
                labels[p + j],
                anchor="ma",
                font=font,
                fill="#f0eadc",
            )
        for i in range(n):
            pic = base.copy()
            for j, m in enumerate(models):
                frames = m.clips[action].extras["frames"]
                ticks = np.cumsum([f[0] + 1 for f in frames])
                k = np.searchsorted(ticks, i % ticks[-1], side="right")
                m.pose(action, k)
                a = angle + (i * 0.68 if action == "WalkingUpright" else 0)
                args = a, 12, 1.30 / m.H, 0.5
                x = j * 640 - 160
                y = 46
                pic.paste(
                    (12, 20, 21),
                    (x, y, x + 960, y + 960),
                    m.show(*args, 1).getchannel(3),
                )
                im = m.show(*args)
                pic.paste(im, (x, y), im)
            proc.stdin.write(pic.tobytes())
proc.stdin.close()
if proc.wait():
    raise RuntimeError("ffmpeg failed")
