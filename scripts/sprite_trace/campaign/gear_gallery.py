"""Build a standalone native-pixel comparison from candidate passenger GLBs."""

import argparse
import base64
import io
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

from inverse_lift import ACTIONS
from lift_john import PHASES
from spatial_pilot import BANK
from spatial_review import review
from stock_fall import ACTIONS as FALLS
from stock_fall import LEAN_KEYS


class Strip:
    def __init__(self):
        self.items = {}
        self.pics = []

    def __call__(self, name, k, d, frames, *panels):
        if len(panels) != 3 or len(self.pics) != k * 16 + d:
            raise ValueError(f"{name}: panels out of order")
        self.pics.append(panels)
        if k + 1 != len(frames) or d != 15:
            return
        pixels = [(im, int(x), int(y)) for row in self.pics for im, x, y in row]
        x0 = min(x for _, x, y in pixels)
        y0 = min(y for _, x, y in pixels)
        w = max(x + im.shape[1] for im, x, y in pixels) - x0
        h = max(y + im.shape[0] for im, x, y in pixels) - y0
        sheet = Image.new("RGBA", (w * 16, h * len(frames) * 3))
        for index, (im, x, y) in enumerate(pixels):
            rgba = (
                np.ascontiguousarray(im, dtype="<u4").view("u1").reshape(*im.shape, 4)
            )
            slot, col = divmod(index, 3)
            row, heading = divmod(slot, 16)
            sheet.paste(
                Image.fromarray(rgba),
                (heading * w + x - x0, (row * 3 + col) * h + y - y0),
            )
        data = io.BytesIO()
        sheet.save(data, format="PNG", compress_level=2)
        self.items[name] = {
            "w": w,
            "h": h,
            "ticks": [f[0] + 1 for f in frames],
            "data": base64.b64encode(data.getvalue()).decode(),
        }
        self.pics = []


def collect(args):
    src, work, root, prior, paired, profile = args
    bank = src.stem
    out = work / bank
    out.mkdir(parents=True, exist_ok=True)
    (out / "frames.json").unlink(missing_ok=True)
    with TemporaryDirectory(dir=out) as tmp:
        staging = Path(tmp) / src.name
        copyfile(src, staging)
        staging.replace(out / src.name)
    actions = set(PHASES)
    if bank.startswith("Soldier B") or bank == "RobinTown":
        actions.update(ACTIONS)
    if bank.startswith("Crossbowman"):
        actions = set(ACTIONS) | FALLS | set(LEAN_KEYS)
    if paired:
        actions.update(ACTIONS)
    strip = Strip()
    review(
        root,
        prior,
        out,
        bank=bank,
        only=actions,
        whole_bank=bank in (BANK, "Guard A00", "Guard B00", "Archer00", "Soldier A00", "Soldier B00"),
        facings=(),
        capture=strip,
        paired=paired,
        profile=profile,
    )
    if strip.pics or not strip.items:
        raise ValueError(f"{bank}: incomplete gallery")
    if json.loads((out / "guard.json").read_text()):
        raise ValueError(f"{bank}: failed temporal review")
    (out / "frames.json").write_text(json.dumps(strip.items))
    return bank


def compact(item):
    """Repack a strip only if the decoded pixels match and the file shrinks."""
    if item.get("format", "png") != "png":
        return item
    raw = base64.b64decode(item["data"], validate=True)
    with Image.open(io.BytesIO(raw)) as sheet:
        # Long actions can exceed the WebP dimension limit.
        if max(sheet.size) > 16383:
            return item
        out = io.BytesIO()
        sheet.save(out, format="WEBP", lossless=True, method=1, exact=True)
        encoded = out.getvalue()
        if len(encoded) >= len(raw):
            return item
        with Image.open(io.BytesIO(encoded)) as check:
            if check.size != sheet.size or check.convert("RGBA").tobytes() != sheet.tobytes():
                raise ValueError("Lossless gallery conversion changed pixels")
    return {**item, "data": base64.b64encode(encoded).decode(), "format": "webp"}


def build(work, html, *, compress=False):
    template = Path(__file__).with_suffix(".html").read_text()
    data = {}
    for path in sorted(work.glob("*/frames.json")):
        clips = json.loads(path.read_bytes())
        if compress:
            for name, item in clips.items():
                clips[name] = compact(item)
        data[path.parent.name] = clips
    if not data:
        raise ValueError("No saved comparisons")
    html.write_text(
        template.replace(
            "/*DATA*/", json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")
        )
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("models", type=Path)
    p.add_argument("work", type=Path)
    p.add_argument("--root", type=Path, default=Path("../phase2"))
    p.add_argument("--prior", type=Path, default=Path("../inverse"))
    p.add_argument("--html", type=Path)
    p.add_argument("--compact", action="store_true", help="Try lossless WebP when building the HTML")
    p.add_argument("--jobs", type=int, default=2)
    p.add_argument(
        "--paired",
        action="store_true",
        help="Review both lift sequences with depth compositing",
    )
    p.add_argument(
        "--profile",
        help="Override the camera and shadow profile for the entire supplied family",
    )
    a = p.parse_args()
    if a.html:
        build(a.work, a.html, compress=a.compact)
    else:
        with ProcessPoolExecutor(a.jobs) as pool:
            for name in pool.map(
                collect,
                [
                    (src, a.work, a.root, a.prior, a.paired, a.profile)
                    for src in sorted(a.models.glob("*.glb"))
                ],
            ):
                print("Completed", name, flush=True)
