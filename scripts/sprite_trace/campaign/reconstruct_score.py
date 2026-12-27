"""Measure GLBs on 16 non-fitting poses at all 16 sprite facings.

Run from output/cast. Each direction of each sampled pose contributes equally,
independent of clip length or timing. Reference offsets remain in game space.
"""

import argparse
import json
from functools import cache, lru_cache
from itertools import islice
from pathlib import Path

import numpy as np
from batches import height
from fidelity import embedded_frames, load
from PIL import Image, ImageDraw
from scipy.ndimage import binary_erosion, distance_transform_edt

# Prefer full-body actions with materially different poses. Keep the same
# ordering across soldier palette variants, regardless of manifest order.
_FAMILIES = (
    "Turning",
    "Climbing",
    "StandingUp",
    "Striking",
    "Parrying",
    "Strafing",
    "Shooting",
    "Aiming",
    "Jumping",
    "Extracting",
    "Hitting",
    "Searching",
    "Special",
    "Pointing",
    "Weeping",
    "Rolling",
    "Dying",
    "Falling",
    "Transition",
)


@cache
def _catalog():
    return json.loads(Path("work/roster.json").read_bytes())


def sample(actions):
    """Select a middle key per action before revisiting longer clips."""
    names = sorted(
        name
        for name, info in actions.items()
        if info["directions"] == 16
        and info["poses"] > 0
        and not name.startswith(("Waiting", "Walking", "Running"))
    )
    ordered = []
    for prefix in _FAMILIES:
        options = [a for a in names if a.startswith(prefix)]
        if options:
            ordered.append(max(options, key=lambda a: actions[a]["poses"]))
    remainder = [n for n in names if n not in ordered]
    ordered.extend(
        sorted(
            remainder,
            key=lambda a: (
                a.startswith(("Being", "Transition", "Wriggle", "Placeholder")),
                -actions[a]["poses"],
                a,
            ),
        )
    )
    result = []
    # Only small special-purpose banks need multiple samples from a clip.
    remaining = {n: list(range(actions[n]["poses"])) for n in ordered}
    while any(remaining.values()):
        for name in ordered:
            options = remaining[name]
            if not options:
                continue
            occupied = [k for a, k in result if a == name]
            if occupied:
                key = max(options, key=lambda k: min(abs(k - j) for j in occupied))
            else:
                key = options[len(options) // 2]
            options.remove(key)
            result.append((name, key))
            if len(result) == 16:
                return result
    if len(result) < 12:
        raise ValueError(f"Only {len(result)} eligible poses")
    return result


@lru_cache(maxsize=512)
def _reference(bank, key, d, k):
    assets = Path("CastViewer/assets")
    x, y, _ = embedded_frames(assets, bank, key)[d][k]
    rgba, mask = load((assets, bank, key, d, k, x, y))
    return rgba[:, :, :3], mask, int(x), int(y)


def _rendered(frame):
    data, w, h, x, y = frame
    rgb = np.frombuffer(data, dtype=np.uint8).reshape(h, w, 3)
    r, g, b = rgb.transpose(2, 0, 1)
    transparent = (r == 0) & (((g == 251) & (b == 0)) | ((g == 0) & (b == 255)))
    return rgb, ~transparent, x, y


def _bounds(pair):
    left = min(x for _, _, x, _ in pair)
    top = min(y for _, _, _, y in pair)
    right = max(x + m.shape[1] for _, m, x, _ in pair)
    bottom = max(y + m.shape[0] for _, m, _, y in pair)
    return left, top, right - left, bottom - top


def _place(pair):
    left, top, width, height = _bounds(pair)
    for _, mask, x, y in pair:
        m = np.zeros((height, width), bool)
        start = (y - top, x - left)
        view = tuple(slice(i, i + n) for i, n in zip(start, mask.shape, strict=True))
        m[view] = mask
        yield m, view


def _contrast(rgb, mask):
    return np.std(rgb[mask] @ np.array([0.2126, 0.7152, 0.0722], dtype="f"))


def measure(ref, render):
    """Foreground IoU, RGB error, contrast discrepancy, symmetric contour gap."""
    (a, sa), (b, sb) = _place((ref, render))
    if not a.any() or not b.any():
        raise ValueError("Empty sprite foreground")
    common = a & b
    iou = common.sum() / (a | b).sum()
    # Ignore backdrop and cast shadow. Disjoint silhouettes receive maximum
    # channel error instead of being rewarded for having no comparable pixels.
    if common.any():
        x = ref[0][common[sa]].astype("f")
        y = render[0][common[sb]]
        rgb = np.abs(x - y).mean()
    else:
        rgb = 255
    contrast = abs(_contrast(*ref[:2]) - _contrast(*render[:2]))
    u = a & ~binary_erosion(a)
    v = b & ~binary_erosion(b)
    edge = (
        distance_transform_edt(~u)[v].mean() + distance_transform_edt(~v)[u].mean()
    ) / 2
    return iou, rgb, contrast, edge


def _sheet(rows, path):
    # A shared crop preserves displacements, even on a climbing animation.
    sizes = [_bounds((a, b)) for _, _, _, a, b in rows]
    width = max(89, max(w for _, _, w, _ in sizes))
    height = max(90, max(h for _, _, _, h in sizes))
    cell = width * 2 + 10
    stride = height + 20
    sheet = Image.new("RGB", (cell * 8, stride * ((len(rows) + 7) // 8)), "#152928")
    draw = ImageDraw.Draw(sheet)
    for i, (name, k, d, a, b) in enumerate(rows):
        x0 = i % 8 * cell
        y0 = i // 8 * stride
        suffix = f"  f{k} d{d}"
        label = name
        while len(label) > 10 and draw.textlength(label + suffix) > cell - 8:
            label = label[:-10] + "..." + name[-6:]
        draw.text((x0 + 2, y0), label + suffix, fill="#ffe4ab")
        (m, sa), (_, sb) = _place((a, b))
        for j, ((rgb, mask, _, _), view) in enumerate(
            zip((a, b), (sa, sb), strict=True)
        ):
            tile = np.empty((height, width, 3), "u1")
            tile[:] = [58, 72, 76]
            y, x = (height - m.shape[0]) // 2, (width - m.shape[1]) // 2
            tile[y : y + m.shape[0], x : x + m.shape[1]][view][mask] = rgb[mask]
            sheet.paste(Image.fromarray(tile), (x0 + j * (width + 2), y0 + 16))
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet.resize((sheet.width * 2, sheet.height * 2), Image.Resampling.NEAREST).save(
        path, compress_level=1
    )


def evaluate(
    bank, source_glb, style="sharp", *, preview=None, threads=1, transform=None
):
    """Return scores against the embedded originals, with optional enlarged PNG.

    IoU and score increase with agreement. RGB and contrast errors use 8-bit
    units. Edge error is in native pixels. The composite is a ranking heuristic
    with one IoU percentage point worth five RGB levels or one pixel of
    contour distance. Optional transform takes and returns a Fast frame.
    """
    from carryfit import subset
    from fastbake import STYLES, Fast

    actions = _catalog()[bank]["actions"]
    poses = sample(actions)
    actor, _ = subset(Path(source_glb), tuple(dict.fromkeys(a for a, _ in poses)))
    raster = Fast(bank, height(bank), threads, style=STYLES[style], model=actor)
    values = []
    sheet = []
    for name, k in poses:
        key = actions[name]["id"]
        clip = raster.clips[name]
        if (
            clip.extras["actionId"] != key
            or len(clip.extras["frames"]) != actions[name]["poses"]
        ):
            raise ValueError(f"{bank}/{name}: mismatched animation")
        matrix = next(islice(raster.matrices(name, k + 1), k, None))
        for d, frame in enumerate(raster.render(matrix)):
            a = _reference(bank, key, d, k)
            if transform is not None:
                frame = transform(frame)
            b = _rendered(frame)
            values.append(measure(a, b))
            if preview is not None:
                sheet.append((name, k, d, a, b))
    if len(values) != len(poses) * 16 or not np.isfinite(values).all():
        raise ValueError(f"{bank}: incomplete or invalid score")
    if preview is not None:
        _sheet(sheet, Path(preview))
    iou, rgb, contrast, edge = np.mean(values, axis=0).tolist()
    score = iou - 0.002 * rgb - 0.001 * contrast - 0.01 * edge
    return {
        "iou": iou,
        "rgb": rgb,
        "contrast": contrast,
        "edge": edge,
        "score": score,
        "poses": len(poses),
        "views": len(values),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bank")
    parser.add_argument("model", type=Path)
    parser.add_argument("--style", default="sharp")
    parser.add_argument("--preview", type=Path)
    args = parser.parse_args()
    print(json.dumps(evaluate(args.bank, args.model, args.style, preview=args.preview)))
