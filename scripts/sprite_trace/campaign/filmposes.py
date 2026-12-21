"""Cache one cycle of cropped RGBA frames per bank at native action timing."""

import concurrent.futures
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image
from render import Model, names

root = Path("film")


def draw(n):
    d = root / n
    d.mkdir(exist_ok=True, parents=True)
    if (d / "ticks.json").exists() and (d / "ticks.json").stat().st_mtime > Path(
        "models", n + ".glb"
    ).stat().st_mtime:
        return
    hero = n in names
    horse = n.startswith("Knight")
    dead = n == "Longchamp Dead"
    size = 1024 if hero or horse else 736
    m = Model(n, size)
    act = (
        "BeingDead"
        if dead
        else "BeggarShowingFace"
        if n == "Mendicant"
        else "RunningUpright"
        if horse
        else "WalkingUpright"
    )
    frames = m.clips[act].extras["frames"]
    ticks = []
    for k, f in enumerate(frames):
        m.pose(act, k)
        args = (
            28 if not horse else 59,
            47 if dead else 10,
            (1.1 if dead else 0.91 if horse else 1.51) / m.H,
            0.16 if dead else 0.51,
        )
        im = m.show(*args)
        a = m.show(*args, 1).getchannel(3).point(lambda v: v // 2)
        shadow = Image.new("RGBA", im.size, (1, 8, 10, 0))
        shadow.putalpha(a)
        shadow.alpha_composite(im)
        box = shadow.getbbox()
        shadow.crop(box).save(d / f"{k}.png", compress_level=2)
        ticks.extend([[k, *box, size]] * (f[0] + 1))
    (d / "ticks.json").write_text(json.dumps(ticks))


if __name__ == "__main__":
    if len(sys.argv) > 1:
        draw(sys.argv[1])
    else:

        def job(n):
            subprocess.run([sys.executable, __file__, n], check=True)

        with concurrent.futures.ThreadPoolExecutor(4) as p:
            list(
                p.map(
                    job,
                    sorted(
                        [f.stem for f in Path("models").glob("*.glb")],
                        key=lambda n: n not in names,
                    ),
                )
            )
