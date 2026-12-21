"""Compose and encode the campaign showcase scenes at 1080p and 25 fps."""

import collections
import csv
import json
import os
import subprocess as sp
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

F = Path("film")
with Path("campaign.csv").open(newline="") as audit:
    counts = collections.Counter(r["bank"] for r in csv.DictReader(audit))
gold = "#e4bd7a"
ivory = "#f6ead2"
muted = "#a3bfba"
bg = (23, 39, 39)


@lru_cache(None)
def font(size, f):
    return ImageFont.truetype(
        os.path.join(
            os.environ.get("CAST_FONTS", "/usr/share/fonts/noto"),
            ["NotoSerif-Regular", "NotoSans-Bold", "NotoSans-Regular"][f] + ".ttf",
        ),
        size,
    )


def text(im, x, y, s, size=30, c=ivory, f=0, a="lm"):
    ImageDraw.Draw(im).text((x, y), s, font=font(size, f), fill=c, anchor=a)


def rule(im, x, y, w):
    d = ImageDraw.Draw(im)
    d.line((x, y, x + w, y), fill="#82795c", width=2)
    d.polygon([(x - 5, y), (x, y - 5), (x + 5, y), (x, y + 5)], fill=gold)


def blank():
    return Image.new("RGB", (1920, 1080), bg)


def header(title, sub):
    im = blank()
    text(im, 86, 67, sub, 24, gold, 1)
    text(im, 82, 143, title, 60)
    rule(im, 86, 211, 1748)
    return im


@lru_cache(None)
def ticks(n):
    return json.loads((F / n / "ticks.json").read_text())


@lru_cache(140)
def asset(n, k, s):
    im = Image.open(F / n / f"{k}.png")
    return im.resize((round(im.width * s), round(im.height * s)), 1)


def pose(im, n, k, x, y, width):
    t = ticks(n)
    i, l, u, _r, _b, w = t[k % len(t)]
    s = width / w
    art = asset(n, i, s)
    im.paste(art, (round(x + (l - w / 2) * s), round(y + (u - w / 2) * s)), art)


def middle(im, x, y, s, size=30, c=ivory, f=0):
    text(im, x, y, s, size, c, f, "mm")


def showart(im, path, x, y, w, h, near=False):
    p = Image.open(path).convert("RGBA")
    s = min(w / p.width, h / p.height)
    p = p.resize((round(p.width * s), round(p.height * s)), 0 if near else 1)
    im.paste(p, (x - p.width // 2, y - p.height // 2), p)


names = {
    "RobinHood": "Robin Hood",
    "RobinTown": "RobinTown",
    "LittleJohn": "Little John",
    "LadyMarian": "Lady Marian",
    "WillScarlet": "Will Scarlet",
    "Sherif": "Sheriff · civilian",
    "sherif": "Sheriff · soldier",
    "ManCivilianOld": "Old man",
    "MarianneWedding": "Marian · wedding",
    "Longchamp Dead": "Longchamp · fallen",
    "PrinceJohn": "Prince John",
    "TaxeCollector": "Tax collector",
    "MerryManBow": "Archer",
    "MerryManStaff": "Staff fighter",
}


def label(n):
    if n in names:
        return names[n]
    for p in ["ManCivilian", "WomanCivilian"]:
        if n.startswith(p):
            return {"Friend": "Friendly", "Poor": "Poor", "Rich": "Wealthy"}[
                n[len(p) :]
            ]
    return names.get(n, n.replace("MerryMan", "Merry Man "))


groups = [
    ("The Merry Men", "MerryManA|MerryManB|MerryManC|MerryManBow|MerryManStaff"),
    ("At court", "PrinceJohn|Guisbourne|Sherif|sherif"),
    ("The opposition", "Longchamp|Scatlock|Trainer|TaxeCollector"),
    ("Faces of the campaign", "Allan|Godwin|Ranulph|Priest"),
    ("Townsmen", "ManCivilianFriend|ManCivilianPoor|ManCivilianRich|ManCivilianOld"),
    ("Townswomen", "WomanCivilianFriend|WomanCivilianPoor|WomanCivilianRich"),
    (
        "Civilian roles and story states",
        "Child|Mendicant|MarianneWedding|Longchamp Dead",
    ),
]
for title, p, a, b in [
    ("Archers", "Archer", 0, 6),
    ("Crossbowmen", "Crossbowman", 0, 6),
    ("Guards  /  A", "Guard A", 0, 6),
    ("Guards  /  B", "Guard B", 0, 6),
    ("Soldiers  /  A", "Soldier A", 0, 6),
    ("Soldiers  /  B", "Soldier B", 0, 6),
    ("Officers  /  A", "Officer", 2, 6),
    ("Officers  /  B", "Officier B", 0, 5),
    ("Mounted knights", "Knight", 1, 4),
]:
    groups.append((title, "|".join(p + f"{i:02}" for i in range(a, b))))
heroes = ["LadyMarian", "LittleJohn", "Friar Tuck", "Stuteley", "WillScarlet"]
if set(counts) != set(
    heroes
    + ["RobinHood", "RobinTown"]
    + [bank for _, line in groups for bank in line.split("|")]
):
    raise ValueError("The film roster does not match campaign.csv")


def turn(n):
    for i in range(150):
        im = blank()
        art = Image.open(F / f"turn{n}{i:03}.jpg")
        im.paste(art, (730, -100))
        if n == "RobinHood":
            text(im, 100, 303, "ROBIN HOOD    /    THE LEGEND OF SHERWOOD", 23, gold, 1)
            text(im, 92, 442, "The campaign", 86)
            text(im, 92, 545, "cast in 3D", 86)
            rule(im, 100, 650, 572)
            text(im, 100, 726, "83 character banks   ·   102 profiles", 31, muted, 2)
        else:
            text(im, 100, 332, "CAVALRY    /    03", 25, gold, 1)
            text(im, 92, 458, "Horse and rider", 77)
            rule(im, 100, 552, 526)
            text(im, 100, 624, "87 clips per mounted bank", 32, muted, 2)
        yield im


@lru_cache(8)
def comparison(bank, width, action=None, directions=None):
    """Frame each track once across the whole motion and all four facings."""
    import numpy as np
    from film_actions import facings, roster_action

    from roster import source

    root = source(bank)
    cache = F / "roster" / bank
    if action:
        cache = cache / action
    act = action or roster_action(bank)
    if directions is None:
        directions = facings(bank)
    profile = json.loads((root / "manifest.json").read_text())["profiles"][0]
    index = json.loads((cache / "index.json").read_text())
    if index["source"][:3] != [
        Path("models", bank + ".glb").stat().st_mtime_ns,
        act,
        list(directions),
    ]:
        raise ValueError(f"Refresh filmposes.py for {bank}")
    model_boxes = index["boxes"]
    original_boxes = {}
    originals = {}
    timeline = {}
    for direction in directions:
        row = next(
            r
            for r in profile["rows"]
            if r["direction"] == direction and r["action"] == act
        )
        sequence = []
        for k, f in enumerate(row["frames"]):
            key = f"{direction}-{k}"
            sequence.extend([key] * (f["delay"] + 1))
            a = np.array(Image.open(root / row["path"] / f["file"]).convert("RGBA"))
            a[(a[:, :, :3] == [0, 251, 0]).all(2)] = 0
            a[(a[:, :, :3] == [0, 0, 255]).all(2)] = [4, 14, 12, 135]
            image = Image.fromarray(a)
            box = image.getbbox()
            if box is None:
                raise ValueError(f"Empty sprite for {bank} {key}")
            originals[key] = image.crop(box)
            original_boxes[key] = np.array(box) + [f["offset_x"], f["offset_y"]] * 2
        timeline[direction] = sequence

    def layout(boxes, height, bottom):
        coords = np.array(list(boxes.values()))
        left, top = coords.min(axis=0)[:2]
        right, base = coords.max(axis=0)[2:]
        scale = min(height / (base - top), (width - 14) / (right - left))
        if bank == "Child":
            scale *= 0.8
        center = (left + right) / 2
        return {
            key: (
                round((l - center) * scale),
                round(bottom - (base - t) * scale),
                max(1, round((r - l) * scale)),
                max(1, round((b - t) * scale)),
            )
            for key, (l, t, r, b) in boxes.items()
        }

    for key, (x, y, w, h) in layout(original_boxes, 209, 440).items():
        originals[key] = (originals[key].resize((w, h), Image.Resampling.NEAREST), x, y)
    return timeline, originals, layout(model_boxes, 369, 851)


@lru_cache(300)
def model_frame(bank, key, w, h, action):
    return Image.open(F / "roster" / bank / (action or "") / (key + ".png")).resize(
        (w, h), Image.Resampling.LANCZOS
    )


def pair(p, n, t, x, width, duration, action=None, directions=None, speed=1):
    from film_actions import facings

    timeline, originals, models = comparison(n, width, action, directions)
    if directions is None:
        directions = facings(n)
    direction = directions[len(directions) * t // duration]
    sequence = timeline[direction]
    key = sequence[(t // speed) % len(sequence)]
    src, l, u = originals[key]
    p.paste(src, (x + l, u), src)
    l, u, w, h = models[key]
    art = model_frame(n, key, w, h, action)
    p.paste(art, (x + l, u), art)


def row_header(title, sub):
    im = header(title, sub)
    text(im, 1832, 147, "ORIGINAL SPRITE    /    3D MODEL BELOW", 23, muted, 1, "rm")
    rule(im, 86, 457, 1748)
    return im


def robins():
    im = row_header("Two versions of Robin", "01    /    CHARACTER DESIGN")
    for j, n in enumerate(["RobinHood", "RobinTown"]):
        x = 510 + j * 900
        middle(im, x, 928, label(n), 41)
        middle(im, x, 990, str(counts[n]) + " CLIPS", 23, gold, 1)
    for i in range(125):
        p = im.copy()
        for j, n in enumerate(["RobinHood", "RobinTown"]):
            pair(p, n, i, 510 + j * 900, 900, 125)
        yield p


def portraits():
    for n in heroes:
        im = header(names.get(n, n), "02    /    FROM PORTRAIT TO MODEL")
        for x, s in [
            (305, "DIALOGUE  +  HUD"),
            (930, "MESH INPUT"),
            (1570, "ANIMATED GLB"),
        ]:
            middle(im, x, 992, s, 24, gold, 1)
        for y, k in [(455, "index"), (784, "hud")]:
            f = json.loads(Path("portraits", k + ".json").read_text())[n][0]
            showart(
                im,
                Path("portraits") / f,
                305,
                y,
                387,
                350 if k == "index" else 227,
                True,
            )
        showart(im, Path("redo/balanced") / (n + ".png"), 930, 590, 534, 684)
        for i in range(100):
            p = im.copy()
            pose(p, n, i, 1570, 587, 721)
            yield p


def parade(page=None):
    from film_actions import LABELS, roster_action

    for j, (title, line) in enumerate(groups):
        if page is not None and j != page:
            continue
        ns = line.split("|")
        w = 1810 / len(ns)
        im = row_header(
            title,
            f"04    /    CAMPAIGN ROSTER                                      {j + 1:02}   /   {len(groups)}",
        )
        for l, n in enumerate(ns):
            x = round(55 + w * (l + 0.5))
            middle(im, x, 906, label(n), 31 if len(ns) < 6 else 27)
            middle(im, x, 966, LABELS[roster_action(n)], 26, gold, 1)
            middle(im, x, 1018, str(counts[n]) + " CLIPS", 20, muted, 1)
        for i in range(90):
            p = im.copy()
            for l, n in enumerate(ns):
                pair(p, n, i, round(55 + w * (l + 0.5)), w, 90)
            yield p


def end():
    im = blank()
    middle(im, 960, 192, "THE CAMPAIGN CAST", 28, gold, 1)
    middle(im, 960, 332, "9,161 named animation clips", 76)
    middle(
        im,
        960,
        446,
        "83 rigged GLBs     /     16 facings     /     906,608 sprite frame entries",
        32,
        muted,
        2,
    )
    rule(im, 300, 541, 1320)
    middle(im, 960, 648, "Reconstructed poses follow the original timing.", 36)
    middle(im, 960, 714, "Some actions share motion across characters.", 36)
    middle(
        im,
        960,
        892,
        "MUSIC     /     SHERWOOD     ·     ORIGINAL GAME SOUNDTRACK",
        23,
        gold,
        1,
    )
    for i in range(125):
        yield im


def ui():
    for n in ["RobinTown", "LadyMarian"]:
        for k in range(75):
            im = Image.open(F / f"{n}-{k:03}.jpg").convert("RGB")
            yield im


def game():
    # Follow the party into and out of the drill. Skip the turnaround at
    # the edge of the capture, where the rear rank leaves the frame.
    for i in [*range(48), *range(118, 150)]:
        p = Image.open(F / "game" / f"{i:03}.png").convert("RGB")
        if i < 48:
            x, y = 380, 262 + 2 * i
            width, height = 896, 504
        else:
            x, y = 468 - 6 * (i - 118), 455 - 6 * (i - 118)
            width, height = 704, 396
        if x + width > p.width or y + height > p.height:
            raise ValueError(f"Capture {i} is too small for the camera crop")
        im = p.crop((x, y, x + width, y + height)).resize((1920, 1080), 0)
        d = ImageDraw.Draw(im)
        d.rectangle((0, 0, 1920, 95), fill=bg)
        text(im, 65, 46, "05    /    IN GAME", 25, gold, 1)
        text(
            im,
            1854,
            46,
            "CastDrill     ·     Six playable heroes     /     Half speed",
            29,
            ivory,
            0,
            "rm",
        )
        yield im
        yield im


def chapter():
    im = blank()
    middle(im, 960, 360, "03    /    ANIMATION", 28, gold, 1)
    middle(im, 960, 493, "Movement in detail", 79)
    middle(
        im,
        960,
        625,
        "Six heroes    /    Original sprites above the reconstructed models",
        32,
        muted,
        2,
    )
    for i in range(75):
        yield im


def encode(key, frames):
    dest = F / (key + ".mp4")
    if dest.exists():
        return
    p = sp.Popen(
        (
            "ffmpeg -v error -y -f rawvideo -pix_fmt rgb24 -s 1920x1080 -r 25 -i - -c:v libx264 -threads 4 -preset veryfast -crf 15 -pix_fmt yuv420p "
            + str(F / (key + "-working.mp4"))
        ).split(),
        stdin=sp.PIPE,
    )
    try:
        for i, im in enumerate(frames):
            if i % 90 == 0:
                im.resize((480, 270)).save(F / f"{key}-check{i:03}.jpg")
            p.stdin.write(im.tobytes())
    finally:
        p.stdin.close()
        p.wait()
    if p.returncode:
        raise RuntimeError("ffmpeg failed for " + key)
    (F / (key + "-working.mp4")).replace(dest)
    print(key, i + 1, flush=True)


if __name__ == "__main__":
    import argparse

    scenes = {
        "open": lambda: turn("RobinHood"),
        "knight": lambda: turn("Knight03"),
        "double": robins,
        "faces": portraits,
        "ranks": parade,
        "end": end,
        "ui": ui,
        "game": game,
        "chapter": chapter,
    }
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenes", nargs="+", choices=scenes)
    F.mkdir(exist_ok=True)
    for key in parser.parse_args().scenes:
        encode(key, scenes[key]())
