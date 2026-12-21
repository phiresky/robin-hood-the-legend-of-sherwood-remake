"""Timed sprite and GLB sequences with a fixed screen pivot across action changes.

Each (action, ticks) plays once over positive ticks. Negative ticks loop the
native timeline for that many ticks. All durations use the 25 Hz game clock.
"""

import json
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image

from roster import source


def facings(directions, duration):
    """Smoothly orbit through native directions, taking the short arc across north."""
    from scipy.interpolate import PchipInterpolator

    if len(directions) == 1:
        return np.full(duration, directions[0], dtype=float)
    stops = np.unwrap(np.array(directions, dtype=float), period=16)
    times = np.linspace(0, duration - 1, len(stops))
    return PchipInterpolator(times, stops)(np.arange(duration))


def _schedule(bank, actions, directions, duration):
    if (
        not actions
        or not directions
        or any(ticks == 0 for _, ticks in actions)
        or sum(abs(ticks) for _, ticks in actions) != duration
    ):
        raise ValueError(f"Incorrect sequence duration or facings for {bank}")
    manifest = source(bank) / "manifest.json"
    d = Path("film", "sequences", str(duration), bank)
    stamp = [
        Path("models", bank + ".glb").stat().st_mtime_ns,
        manifest.stat().st_mtime_ns,
        list(map(list, actions)),
        list(directions),
        Path(__file__).stat().st_mtime_ns,
    ]
    return manifest, d, stamp


def _render(m, angle, zoom):
    args = angle, 33, zoom / m.H, 0.5
    im = m.show(*args)
    sh = Image.new("RGBA", im.size, (1, 8, 10, 0))
    sh.putalpha(m.show(*args, 1).getchannel(3).point(lambda v: v // 2))
    sh.alpha_composite(im)
    return sh


def prepare(bank, actions, directions, duration):
    """Render only distinct poses used by the shot, then publish the time index."""
    manifest, d, stamp = _schedule(bank, actions, directions, duration)
    target = d / "index.json"
    if target.exists() and json.loads(target.read_bytes())["stamp"] == stamp:
        return
    from render import Model

    d.mkdir(exist_ok=True, parents=True)
    profile = json.loads(manifest.read_bytes())["profiles"][0]
    rows = {(r["action"], r["direction"]): r for r in profile["rows"]}
    timeline = []
    angles = facings(directions, duration)
    sprites = {}
    shots = {}
    for name, length in actions:
        for i in range(abs(length)):
            direction = angles[len(timeline)]
            facing = round(direction) % 16
            row = rows[name, facing]
            frames = row["frames"]
            ends = np.cumsum([f["delay"] + 1 for f in frames])
            time = i % ends[-1] if length < 0 else i * ends[-1] // length
            k = int(np.searchsorted(ends, time, side="right"))
            key = (name, k, facing)
            sprites.setdefault(key, len(sprites))
            pose = (name, k, direction)
            shots.setdefault(pose, len(shots))
            timeline.append([sprites[key], shots[pose], name])
    horse = bank.startswith("Knight")
    size = 720 if horse or bank.startswith("Guard ") else 608
    model = Model(bank, size, actions=tuple(n for n, _ in actions))
    # Construct one bounding rectangle per track covering every selected
    # pose. A shared origin prevents bobbing as weapons rise or hands move.
    source_boxes = {}
    model_boxes = {}
    for (name, k, facing), key in sprites.items():
        row = rows[name, facing]
        f = row["frames"][k]
        arr = np.array(
            Image.open(manifest.parent / row["path"] / f["file"]).convert("RGBA")
        )
        arr[(arr[:, :, :3] == [0, 251, 0]).all(2)] = 0
        arr[(arr[:, :, :3] == [0, 0, 255]).all(2)] = [4, 14, 12, 135]
        pic = Image.fromarray(arr)
        crop = pic.getbbox()
        if not crop:
            raise ValueError(f"Empty sprite for {bank} {name} {k} {facing}")
        pic.crop(crop).save(d / f"s{key}.png", compress_level=1)
        source_boxes[key] = (
            np.array(crop) + [f["offset_x"], f["offset_y"]] * 2
        ).tolist()
    # Adjacent views of a held keyframe share one set of skinned vertices.
    previous = None
    for name, k, facing in sorted(shots):
        key = shots[name, k, facing]
        if (name, k) != previous:
            model.pose(name, k)
            previous = (name, k)
        zoom = 0.8 if horse or bank.startswith("Guard ") else 1.0
        for _ in range(4):
            art = _render(model, (8 - facing) * 22.5, zoom)
            l, t, r, b = art.getbbox()
            if min(l, t) > 0 and max(r, b) < size:
                break
            zoom *= 0.78
        else:
            raise ValueError(f"Cropped GLB for {bank} {name} {k} {facing}")
        model_boxes[key] = [(v - size / 2) / zoom for v in (l, t, r, b)]
        art.crop((l, t, r, b)).save(d / f"m{key}.png", compress_level=1)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(
        json.dumps(
            {"stamp": stamp, "timeline": timeline, "s": source_boxes, "m": model_boxes}
        )
    )
    tmp.replace(target)
    print(bank, len(shots), "poses", flush=True)


@lru_cache(10)
def _load(bank, actions, directions, duration, width):
    _, d, stamp = _schedule(bank, actions, directions, duration)
    data = json.loads((d / "index.json").read_bytes())
    if data["stamp"] != stamp:
        raise ValueError(f"Rebuild stale sequence for {bank}")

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

    return d, data["timeline"], layout(data["s"], 209, 440), layout(data["m"], 369, 851)


@lru_cache(256)
def _pic(path, w, h, mode):
    return Image.open(path).resize((w, h), mode)


def pair(canvas, bank, actions, directions, tick, x, width, duration):
    """Paste a source frame over its matching 3D pose. Return its action name."""
    d, timeline, sprite, model = _load(
        bank, tuple(map(tuple, actions)), tuple(directions), duration, width
    )
    native, rendered, name = timeline[tick]
    for prefix, k, layout, mode in [
        ("s", native, sprite, Image.Resampling.NEAREST),
        ("m", rendered, model, Image.Resampling.LANCZOS),
    ]:
        dx, y, w, h = layout[str(k)]
        im = _pic(d / f"{prefix}{k}.png", w, h, mode)
        canvas.paste(im, (round(x + dx), y), im)
    return name
