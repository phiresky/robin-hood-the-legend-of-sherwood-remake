"""Fit a shared camera, sample grid and directional light to each campaign bank.

Run from output/cast with the active model snapshot as the first argument.
The emitted shadow field is passed unchanged to Fast.render.
"""

import argparse
import json
from pathlib import Path
from typing import NamedTuple

from batches import height
from carryfit import subset
from fastbake import STYLES, Fast
from inverse_shadow import _accept, _measure, _poses
from pixel_cast import read, transform
from reconstruct_score import _catalog, sample


class Profile(NamedTuple):
    """The packed layout consumed by the campaign renderer."""

    dx: float
    dz: float
    dilation: int
    width: float = 0
    depth: float = 0
    offset: float = 0
    fill: float = 0
    edge: float = 0
    coverage: int = 2
    pitch: float = 33
    shift_x: float = 0
    shift_y: float = 0
    azimuth: float = 0
    elevation: float = 0
    shadow_coverage: int = 2
    rotated: int = 0
    mip_bias: int = 0


def expand(previous, style):
    """Expand all older shadow layouts to the same neutral profile."""
    values = tuple(previous or (0, 0.065, 3 if style == "calibrated" else 0))
    if len(values) not in (3, 9, 17):
        raise ValueError(f"Unknown profile format {previous!r}")
    return Profile(*values)


def _loss(scores):
    shadow, overlap, mae, contrast = scores
    return (1 - overlap) * 255 + overlap * mae + 0.2 * contrast + (1 - shadow) * 18


def _search(raster, train, held, start, apply):
    def measure(poses, profile):
        return _measure(raster, poses, profile, apply)

    current = start
    score = measure(train, start)
    # First align camera and shadow. The ground projection follows the
    # camera through subpixel changes so contacts remain at the same depth.
    for changes in (
        [{"pitch": x} for x in (31.5, 32.25, 33.75, 34.5)],
        [{"shift_x": x} for x in (-0.25, 0.25)],
        [{"shift_y": y} for y in (-0.4, 0.4)],
        [{"rotated": 1}],
        [{"shadow_coverage": t} for t in (1, 3, 4)],
        [{"dz": current.dz + offset} for offset in (-0.02, 0.02)],
        [{"dx": x} for x in (-0.01, 0.01)],
        [{"dilation": d} for d in (0, 1, 2, 3)],
    ):
        origin = current
        for change in changes:
            trial = origin._replace(**change)
            if trial == origin:
                continue
            value = measure(train, trial)
            if value[1] >= score[1] and _loss(value) < _loss(score):
                current, score = trial, value

    geometry = current
    # A single directional key and its corresponding specular half vector
    # illuminate every material. Include coarse and fine mip levels.
    for changes in (
        [
            {"azimuth": az, "elevation": el}
            for az in (-75, -45, 0)
            for el in (40, 62, 78)
        ],
        [{"mip_bias": bias} for bias in (-1, 1)],
        [{"fill": f} for f in (0, 0.18, 0.32)],
    ):
        origin = current
        for change in changes:
            trial = origin._replace(**change)
            if trial == origin:
                continue
            value = measure(train, trial)
            if value[3] <= score[3] + 1.5 and _loss(value) < _loss(score):
                current, score = trial, value

    lighting = start._replace(
        fill=current.fill,
        azimuth=current.azimuth,
        elevation=current.elevation,
        mip_bias=current.mip_bias,
    )
    before = measure(held, start)
    best = start
    result = before
    for candidate in dict.fromkeys((current, geometry, lighting)):
        if candidate == start:
            continue
        test = measure(held, candidate)
        if _accept(before, test) and _loss(test) < _loss(result):
            best, result = candidate, test
    return best, before, result


def calibrate(bank, model: Path, params, previous=None, transform=None):
    actions = _catalog()[bank]["actions"]
    keys = sample(actions)
    train = keys[::4]
    valid = keys[1::2]
    actor, _ = subset(model, tuple(name for name, _ in train + valid))
    raster = Fast(bank, height(bank), 1, model=actor, style=STYLES[params["style"]])
    raster.view = None  # The search supplies its own camera and light.
    poses = _poses(bank, raster, actions, train)
    held = _poses(bank, raster, actions, valid)
    start = expand(previous, params["style"])
    best, before, after = _search(raster, poses, held, start, transform)
    fields = ("shadow_iou", "iou", "rgb", "contrast")
    return {
        "shadow": best if best != start else previous,
        "before": dict(zip(fields, before, strict=True)),
        "after": dict(zip(fields, after, strict=True)),
    }


def fit(bank, model: Path, params, previous=None, transform=None):
    return calibrate(bank, model, params, previous, transform)["shadow"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prior", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("banks", nargs="+")
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    for bank in args.banks:
        p = args.prior
        params = read(p, bank, "light")
        previous = read(p, bank, "fit")["shadow"]
        apply = transform(params, read(p, bank, "surface")["lighting"]["lut"])
        result = calibrate(
            bank, p / "models" / (bank + ".glb"), params, previous, apply
        )
        out = args.out / (bank + ".json")
        out.with_suffix(".tmp").write_text(json.dumps(result, indent=2))
        out.with_suffix(".tmp").replace(out)
        print(bank, result, flush=True)
