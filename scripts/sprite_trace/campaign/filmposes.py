"""Cache one cycle of cropped RGBA frames per bank at native action timing."""

import concurrent.futures
import json
import subprocess
import sys
from pathlib import Path

from film_actions import ACTIONS, facings, roster_action
from PIL import Image

from render import Model, names

root = Path("film")


def draw(n):
    if n in ACTIONS:
        return draw_roster(n)
    d = root / n
    d.mkdir(exist_ok=True, parents=True)
    if (d / "ticks.json").exists() and (d / "ticks.json").stat().st_mtime > Path(
        "models", n + ".glb"
    ).stat().st_mtime:
        return
    size = 1024
    m = Model(n, size)
    act = roster_action(n)
    frames = m.clips[act].extras["frames"]
    ticks = []
    for k, f in enumerate(frames):
        m.pose(act, k)
        args = (28, 10, 1.51 / m.H, 0.51)
        im = m.show(*args)
        a = m.show(*args, 1).getchannel(3).point(lambda v: v // 2)
        shadow = Image.new("RGBA", im.size, (1, 8, 10, 0))
        shadow.putalpha(a)
        shadow.alpha_composite(im)
        box = shadow.getbbox()
        shadow.crop(box).save(d / f"{k}.png", compress_level=2)
        ticks.extend([[k, *box, size]] * (f[0] + 1))
    (d / "ticks.json").write_text(json.dumps(ticks))


def draw_roster(n, action=None, directions=None, model=None):
    """Render the same pose at discrete game facings before moving the skeleton."""
    d = root / "roster" / n
    if action:
        d = d / action
    if directions is None:
        directions = facings(n)
    d.mkdir(parents=True, exist_ok=True)
    metadata = d / "index.json"
    act = action or roster_action(n)
    signature = [
        Path("models", n + ".glb").stat().st_mtime_ns,
        act,
        list(directions),
        Path(__file__).stat().st_mtime_ns,
    ]
    if metadata.exists() and json.loads(metadata.read_text())["source"] == signature:
        return
    horse = n.startswith("Knight")
    dead = n == "Longchamp Dead"
    # Leave space for the lance or polearm above the character.
    long_weapon = horse or n.startswith("Guard ")
    size = 768 if long_weapon or action else 624
    m = model or Model(n, size)
    frames = m.clips[act].extras["frames"]
    boxes = {}
    for k in range(len(frames)):
        m.pose(act, k)
        for direction in directions:
            args = (
                (8 - direction) * 22.5,
                33,
                (0.81 if long_weapon or action else 1.08) / m.H,
                0.16 if dead else 0.50,
            )
            im = m.show(*args)
            a = m.show(*args, 1).getchannel(3).point(lambda v: v // 2)
            shadow = Image.new("RGBA", im.size, (1, 8, 10, 0))
            shadow.putalpha(a)
            shadow.alpha_composite(im)
            box = shadow.getbbox()
            key = f"{direction}-{k}"
            boxes[key] = box
            shadow.crop(box).save(d / f"{key}.png", compress_level=1)
    metadata.write_text(json.dumps({"source": signature, "boxes": boxes}))
    print(n, act, len(boxes), flush=True)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        draw(sys.argv[1])
    else:

        def job(n):
            subprocess.run([sys.executable, __file__, n], check=True)

        with concurrent.futures.ThreadPoolExecutor(3) as p:
            list(
                p.map(
                    job,
                    sorted(
                        [f.stem for f in Path("models").glob("*.glb")],
                        key=lambda n: n not in names,
                    ),
                )
            )
