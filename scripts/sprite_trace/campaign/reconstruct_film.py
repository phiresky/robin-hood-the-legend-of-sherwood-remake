"""Film selected unmodified audit entries and their native RGB error fields."""

import argparse
import base64
import json
import os
import subprocess
from functools import cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from reconstruct_pixels import decode
from reconstruct_report import metrics

SHOTS = [
    ("RobinHood", "Robin Hood", "TransitionLoadingBow", "Nocking an arrow", 4, 10),
    ("LadyMarian", "Marian", "RunningUpright", "Cloak in motion", 5, 13),
    ("LittleJohn", "Little John", "TransitionRaisingSword", "Drawing the staff", 6, 10),
    ("Scatlock", "Scatlock", "RunningUpright", "Carrying the axe", 6, 9),
    ("WillScarlet", "Will Scarlet", "StrikingRoundRightSword", "Flail swing", 3, 11),
    (
        "Soldier A00",
        "Sword and shield",
        "TransitionRaisingSword",
        "Drawing the sword",
        6,
        12,
    ),
    ("Soldier B00", "Greatsword", "WalkingUpright", "Two-handed grip", 8, 5),
    ("Crossbowman00", "Crossbowman", "TransitionLoadingBow", "Loading the bolt", 4, 9),
    ("Officer02", "Officer", "RunningUpright", "Mantle in motion", 3, 11),
    ("Knight03", "Mounted knight", "StrikingRoundRightSword", "Mounted swing", 6, 11),
]
MINT = "#9cdec6"
WHITE = "#f1eee5"
GOLD = "#f1c281"


@cache
def font(size, serif):
    family = "NotoSerif-Medium.ttf" if serif else "NotoSans-Bold.ttf"
    return ImageFont.truetype(
        str(Path(os.getenv("CAST_FONTS", "/usr/share/fonts/noto")) / family), size
    )


def panels(first, second):
    bg = np.array([57, 69, 67], dtype="u1")
    out = []
    for field in [first, second]:
        rgb = field.view("u1").reshape(*field.shape, 4)[:, :, :3].copy()
        rgb[field == 0] = bg
        rgb[field == 0xFFFF0000] = bg * 0.45
        out.append(rgb)
    a, b = [
        np.where(f == 0, 0, np.where(f == 0xFFFF0000, 1, 2)) for f in (first, second)
    ]
    residual = np.abs(out[0].astype("f") - out[1]).mean(2)
    t = np.minimum(1, residual / 135)
    heat = np.empty_like(out[0])
    heat[:] = [35, 45, 47]
    heat[a != b] = [187, 123, 255]
    heat[(a == 2) & (b != 2)] = [255, 153, 121]
    heat[(b == 2) & (a != 2)] = [120, 218, 255]
    both = (a == 2) & (b == 2)
    heat[both] = np.stack([40 + 215 * t, 15 + 220 * t * t, 96 - 57 * t], 2)[both]
    heat[both & (residual == 0)] = [105, 245, 172]
    return [*out, heat]


def shot(prior, root, number, spec):
    bank, title, action, caption, *views = spec
    key = json.loads((root / "roster.json").read_bytes())[bank]["actions"][action]["id"]
    path = Path("comparisons") / bank.encode().hex() / f"{key}.js"
    _, _, original, images = json.loads(
        (prior / path).read_text().removeprefix("receiveFrames(")[:-1]
    )
    _, _, updated, rendered = json.loads(
        (root / path).read_text().removeprefix("receivePixels(")[:-1]
    )
    frames = []
    bounds = []
    for d in map(str, views):
        for k, ((ticks, pts), ((_, current), values)) in enumerate(
            zip(original[d], updated[d], strict=True)
        ):
            pair = []
            for (x, y, name), data in [(pts[0], images), (current, rendered)]:
                pic = decode(base64.b64decode(data[name]))
                x, y = int(x), int(y)
                bounds.append((x, y, x + pic.shape[1], y + pic.shape[0]))
                pair.append((x, y, pic))
            frames.append((d, k, ticks, pair, values))
    left, top = np.min(bounds, 0)[:2]
    w, h = np.max(bounds, 0)[2:] - [left, top]
    scale = int(min(548 // w, 520 // h))
    times = np.cumsum([v[2] for v in frames])
    ids = np.searchsorted(times, np.arange(100) * times[-1] / 100, side="right")
    for idx in np.unique(ids):
        d, k, _, pair, values = frames[idx]
        padded = []
        for x, y, pic in pair:
            layer = np.zeros((h, w), dtype="<u4")
            layer[
                y - top : y - top + pic.shape[0], x - left : x - left + pic.shape[1]
            ] = pic
            padded.append(layer)
        canvas = Image.new("RGB", (1920, 1080), "#101719")
        pen = ImageDraw.Draw(canvas)

        def label(x, y, text, size, color=WHITE, align="lm", serif=False, pen=pen):
            pen.text((x, y), text, fill=color, font=font(size, serif), anchor=align)

        label(
            65,
            59,
            f"CAMPAIGN    /    PIXEL AUDIT      {number:02}  OF  {len(SHOTS)}",
            23,
            MINT,
        )
        label(65, 139, title, 65, serif=True)
        label(1855, 70, caption, 35, GOLD, "rm")
        label(
            1855,
            134,
            f"Facing {int(d):02}    /    Frame {k:02}    /    {scale}× native size",
            27,
            WHITE,
            "rm",
        )
        for i, (name, field) in enumerate(
            zip(
                ("Original sprite", "Reconstructed sprite", "Pixel error"),
                panels(*padded),
                strict=True,
            )
        ):
            x = 65 + 605 * i
            label(x, 235, name, 31)
            pen.rounded_rectangle(
                (x, 275, x + 580, 835),
                radius=12,
                fill=tuple(field[0, 0].tolist())
                if not padded[0][0, 0] and not padded[1][0, 0]
                else ("#232d2f" if i == 2 else "#394543"),
            )
            canvas.paste(
                Image.fromarray(field).resize(
                    (w * scale, h * scale), Image.Resampling.NEAREST
                ),
                (int(x + 290 - w * scale // 2), int(555 - h * scale // 2)),
            )
        a, b = metrics(values[:9]), metrics(values[9:])
        label(65, 894, f"Color error     {a['mae']:.1f}  to  {b['mae']:.1f}", 30)
        label(670, 894, f"Overlap     {b['iou']:.1f}%", 30)
        label(1275, 894, f"Exact RGB565     {values[13]} / {sum(values[9:12])}", 30)
        pen.line((65, 945, 1855, 945), fill="#3e4b4d", width=2)
        for x, color, name in [
            (65, "#ff9979", "Missing"),
            (330, "#78daff", "Extra"),
            (530, "#bb7bff", "Shadow"),
            (800, "#ffe12d", "High RGB error"),
            (1170, "#994795", "Low RGB error"),
            (1540, "#69f5ac", "Exact RGB"),
        ]:
            pen.ellipse((x, 989, x + 22, 1011), fill=color)
            label(x + 38, 1000, name, 26)
        raw = canvas.tobytes()
        for _ in range(np.count_nonzero(ids == idx)):
            yield raw


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prior", type=Path)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    dest = args.root / "pixel-review.mp4"
    tmp = dest.with_suffix(".partial.mp4")
    with subprocess.Popen(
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
            "-an",
            "-threads",
            "3",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "15",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(tmp),
        ],
        stdin=subprocess.PIPE,
    ) as encoder:
        for i, spec in enumerate(SHOTS, 1):
            for raw in shot(args.prior, args.root, i, spec):
                encoder.stdin.write(raw)
    if encoder.returncode:
        raise RuntimeError("Film encoding failed")
    tmp.replace(dest)
