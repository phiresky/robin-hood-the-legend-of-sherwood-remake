"""Film the original and rebaked game sprites beside an orbiting campaign GLB."""

import argparse
import json
import os
import subprocess
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from render import Model
from roster import source
from sequence import facings

GOLD = "#edc284"
INK = "#f4ede0"
MINT = "#9bc5bc"


@lru_cache(None)
def font(size, serif):
    face = "NotoSerif-Regular" if serif else "NotoSans-Bold"
    return ImageFont.truetype(
        str(Path(os.getenv("CAST_FONTS", "/usr/share/fonts/noto")) / f"{face}.ttf"),
        size,
    )


def text(canvas, x, y, label, size, color, anchor="lm", serif=False):
    ImageDraw.Draw(canvas).text(
        (x, y), label, font=font(size, serif), fill=color, anchor=anchor
    )


def rows(folder):
    profile = json.loads((folder / "manifest.json").read_bytes())["profiles"][0]
    return {
        (r["action"], r["direction"]): [
            (
                folder / r["path"] / f["file"],
                f["offset_x"] - profile["center_x"],
                f["offset_y"] - profile["center_y"],
                f["delay"] + 1,
            )
            for f in r["frames"]
        ]
        for r in profile["rows"]
    }


@lru_cache(384)
def sprite(path):
    pixels = np.array(Image.open(path).convert("RGBA"))
    pixels[(pixels[:, :, :3] == [0, 251, 0]).all(2)] = 0
    pixels[(pixels[:, :, :3] == [0, 0, 255]).all(2)] = [0, 8, 7, 130]
    return Image.fromarray(pixels)


def shot(root, fallback, spec, number, total):
    bank = spec["bank"]
    folder = f"Cast {bank}.rhs.d"
    old = rows(source(bank))
    new = rows(root / "patch" / folder)
    duration = sum(length for _, length, _ in spec["actions"])
    turns = facings(spec["directions"], duration)
    model = Model(
        bank,
        1024,
        actions=[name for name, _, _ in spec["actions"]],
        models=root / "models",
    )
    frames = []
    boxes = []
    for action, length, caption in spec["actions"]:
        for t in range(length):
            facing = turns[len(frames)]
            key = action, round(facing) % 16
            times = np.cumsum([f[-1] for f in old[key]])
            k = int(np.searchsorted(times, t * times[-1] // length, side="right"))
            points = []
            for row in (old, new):
                path, x, y, delay = row[key][k]
                if row is new and not path.exists():
                    path = fallback / folder / "frames" / path.name
                if delay != old[key][k][-1]:
                    raise ValueError(f"{bank}/{action} changed tick timing")
                art = sprite(path)
                boxes.append(np.array(art.getbbox()) + [x, y, x, y])
                points.append((path, x, y))
            frames.append((action, k, facing, caption, points))
    left, top, *_ = np.min(boxes, axis=0)
    _, _, right, bottom = np.max(boxes, axis=0)
    scale = min(510 / (right - left), 555 / (bottom - top))
    center = (left + right) * 0.5
    base = Image.new("RGB", (1920, 1080), "#122527")
    d = ImageDraw.Draw(base)
    d.rectangle((1120, 0, 1919, 1079), fill="#193032")
    text(
        base,
        76,
        80,
        f"ROBIN HOOD     /     CAMPAIGN CAST                                      {number:02}    OF    {total:02}",
        24,
        GOLD,
    )
    text(base, 72, 174, spec["title"], 76, INK, serif=True)
    d.line((75, 256, 1045, 256), fill="#667570", width=2)
    for x, label in [
        (300, "ORIGINAL"),
        (820, "UPDATED SPRITE"),
        (1520, "RIGGED MODEL"),
    ]:
        text(base, x, 927, label, 25, MINT, "mm")
    zoom = spec.get("zoom", 1.24)
    # A single camera scale keeps the feet stationary throughout each shot.
    # Check every silhouette before encoding so long weapons stay in frame.
    for attempt in range(6):
        previous = None
        for action, k, facing, _, _ in frames:
            if previous != (action, k):
                model.pose(action, k)
                previous = (action, k)
            args = ((8 - facing) * 22.5, 33, zoom / model.H, 0.5)
            l, t, r, b = model.show(*args).getbbox()
            if l < 48 or r > 976 or t < 45 or b > 970:
                zoom *= 0.86
                break
        else:
            break
    else:
        raise ValueError(f"Unable to frame {bank}")
    previous = None
    for i, (action, k, facing, caption, points) in enumerate(frames):
        im = base.copy()
        for x0, (path, x, y) in zip((300, 820), points, strict=True):
            raw = sprite(path)
            tile = raw.resize(
                (round(raw.width * scale), round(raw.height * scale)),
                Image.Resampling.NEAREST,
            )
            im.paste(
                tile,
                (round(x0 + (x - center) * scale), round(865 + (y - bottom) * scale)),
                tile,
            )
        if previous != (action, k):
            model.pose(action, k)
            previous = (action, k)
        args = ((8 - facing) * 22.5, 33, zoom / model.H, 0.5)
        art = model.show(*args)
        shadow = model.show(*args, 1).getchannel(3).point(lambda v: v // 2)
        box = (1100, 70, 1940, 910)
        im.paste((3, 8, 7), box, shadow.resize((840, 840), Image.Resampling.LANCZOS))
        art = art.resize((840, 840), Image.Resampling.LANCZOS)
        im.paste(art, box, art)
        text(im, 76, 1020, caption, 31, INK)
        d = ImageDraw.Draw(im)
        d.line((1120, 1020, 1844, 1020), fill="#476363", width=4)
        d.line(
            (1120, 1020, 1120 + round(724 * (i + 1) / duration), 1020),
            fill=GOLD,
            width=4,
        )
        yield im


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("plan", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--fallback", type=Path, default=Path("../audit/base"))
    parser.add_argument("--index", type=int)
    args = parser.parse_args()
    plan = json.loads(args.plan.read_bytes())
    command = [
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
        "-c:v",
        "libx264",
        "-threads",
        "3",
        "-crf",
        "16",
        "-preset",
        "fast",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(args.output),
    ]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        for i, spec in enumerate(plan, 1):
            if args.index is not None and i != args.index:
                continue
            print(i, spec["title"], flush=True)
            for frame in shot(args.root, args.fallback, spec, i, len(plan)):
                encoder.stdin.write(frame.tobytes())
    if encoder.returncode:
        raise SystemExit(encoder.returncode)
