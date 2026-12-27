"""Compare native-pixel rim treatments without changing the model or silhouette."""

import argparse
import base64
import csv
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from edge_study import extract, light
from fidelity import embedded_frames
from PIL import Image, ImageDraw, ImageFont
from pixel_light import palette
from reconstruct_pixels import decode, reader
from scipy.ndimage import binary_erosion, convolve

# The alpha mask is immutable. No original sprite samples enter a filter.
COLORS = {
    "black": (0, 0, 0),
    "gray": (70, 70, 70),
    "cream": (150, 120, 85),
    "brown": (100, 65, 35),
    "umber": (64, 39, 20),
    "cool": (42, 72, 115),
    "orange": (138, 58, 14),
}
KERNEL = np.array([[0, 1, 0], [1, 0, 1], [0, 1, 0]], "f")


def features(rgb, mask):
    def neighbors(arr):
        return convolve(arr.astype("f"), KERNEL, mode="constant")

    n = neighbors(mask)
    mean = np.stack(
        [neighbors(t * mask) for t in rgb.transpose(2, 0, 1)], 2
    ) / np.maximum(n[:, :, None], 1)
    mean[n == 0] = rgb[n == 0]
    padded = np.pad(mask, 1).astype("f")
    direction = (
        padded[2:, 1:-1] - padded[:-2, 1:-1] + padded[1:-1, 2:] - padded[1:-1, :-2]
    ) / 2
    return np.dstack((rgb, mean, n, direction))


def options():
    yield "unfiltered", 0
    for name in (
        *COLORS,
        "linear brown",
        "coverage",
        "key light",
        "reverse key",
        "soften",
        "sharpen",
        "contrast",
        "warm highlights",
        "brown + sharpen",
        "brown + RGB565",
        "brown + coverage",
    ):
        for amount in (0.15, 0.25, 0.35, 0.5):
            yield name, amount
    yield "RGB565", 1


def filter_rgb(data, name, amount):
    rgb, mean, n, angle = np.split(data, [3, 6, 7], axis=-1)
    warm = np.array(COLORS["brown"], "f")
    a = amount
    if name == "unfiltered" or (amount == 0 and name != "RGB565"):
        return rgb
    if name in COLORS:
        value = rgb * (1 - a) + np.array(COLORS[name]) * a
    elif name == "linear brown":
        value = ((1 - a) * rgb**2.2 + a * warm**2.2) ** (1 / 2.2)
    elif name in ("key light", "reverse key"):
        value = rgb * (1 + angle * a * (1 if name == "key light" else -1))
    elif name == "soften":
        value = rgb + (mean - rgb) * a
    elif name == "sharpen":
        value = rgb + (rgb - mean) * a
    elif name == "contrast":
        value = rgb + (rgb - 90) * a
    elif name == "warm highlights":
        value = rgb * (1 + a * np.array([0.5, 0.1, -0.35]))
    elif name == "brown + sharpen":
        value = (rgb + 0.25 * (rgb - mean)) * (1 - a) + warm * a
    elif name in ("coverage", "brown + coverage"):
        # A narrow region with fewer solid neighbors receives more matte.
        blend = a * np.clip((4 - n) * 0.65, 0.5, 1.5)
        value = rgb * (1 - blend) + (warm if name == "brown + coverage" else 0) * blend
    elif name == "RGB565":
        value = palette(rgb)
    elif name == "brown + RGB565":
        value = palette(rgb * (1 - a) + warm * a)
    else:
        raise ValueError(name)
    return np.maximum(np.rint(value).clip(0, 255), [1, 0, 0]).astype("f")


def study(bank, root, *, example_only=False):
    groups = [[], []]
    example = None
    with ZipFile(root / "incremental" / (bank + ".zip")) as z:
        rows, get = reader(z)
        for row in rows:
            action = row["action"]
            if action not in {
                "WaitingUpright",
                "WalkingUpright",
                "WaitingAlerted",
                "WalkingSword",
                "WalkingBackwards",
                "RunningUpright",
                "StandingUp",
                "StrikingRightSword",
                "Sitting",
                "FallingBackwards",
            }:
                continue
            d = row["direction"]
            refs = embedded_frames(Path("CastViewer/assets"), bank, row["action_id"])[d]
            for k in sorted({0, len(row["frames"]) // 2}):
                x, y, raw = refs[k]
                target, fg = extract(decode(base64.b64decode(raw)))
                u, v, _, model = get(row, row["frames"][k])
                rgb, mask = extract(model)
                data = features(rgb, mask)
                edge = mask & ~binary_erosion(mask)
                yy, xx = np.where(edge)
                sy, sx = yy + int(v - y), xx + int(u - x)
                valid = (sy >= 0) & (sx >= 0) & (sy < fg.shape[0]) & (sx < fg.shape[1])
                valid[valid] = fg[sy[valid], sx[valid]]
                iy, ix = yy[valid], xx[valid]
                inside = fg & ~binary_erosion(fg)
                groups[int(not action.startswith(("Waiting", "Walking")))].append(
                    (
                        data[iy, ix],
                        target[sy[valid], sx[valid]],
                        data[edge],
                        target[inside],
                    )
                )
                if action == "WaitingUpright" and k == 0 and d == 8:
                    example = (target, fg, x, y, rgb, mask, u, v, edge, data)
                    if example_only:
                        return [], example
    if example_only:
        return [], None
    split = [list(map(np.concatenate, zip(*arr, strict=True))) for arr in groups]
    for part in split:
        if len(part) != 4:
            raise ValueError(f"{bank} needs a test and training split")

    def score(split, name, a):
        data, ref, rim, src = split
        pixels = filter_rgb(data, name, a)
        delta = np.abs(pixels - ref)
        y1 = filter_rgb(rim, name, a) @ light
        y2 = src @ light
        return (
            float(delta.mean()),
            float(abs(y1.std() - y2.std())),
            float(abs(y1.mean() - y2.mean())),
            float(
                np.mean(
                    np.all(
                        pixels.astype("u1") >> [3, 2, 3]
                        == ref.astype("u1") >> [3, 2, 3],
                        axis=1,
                    )
                )
            ),
        )

    rows = []
    for name, a in options():
        fit = score(split[0], name, a)
        check = score(split[1], name, a)
        rows.append([bank, name, a, *fit, *check, len(split[1][0])])
    return rows, example


def sheet(path, items):
    treatments = [
        ("original", 0),
        ("unfiltered", 0),
        ("black", 0.35),
        ("gray", 0.35),
        ("soften", 0.5),
        ("key light", 0.35),
        ("brown", 0.35),
        ("linear brown", 0.35),
        ("brown + coverage", 0.35),
        ("brown + sharpen", 0.35),
    ]
    cell = 230
    page = Image.new(
        "RGB", (cell * len(treatments), 48 + cell * len(items)), (18, 26, 29)
    )
    pen = ImageDraw.Draw(page)
    font = ImageFont.load_default(size=17)
    for i, (name, a) in enumerate(treatments):
        pen.text((cell * i + 12, 12), name.title(), font=font, fill="#c4eddc")
        for j, (bank, (target, fg, x, y, rgb, mask, u, v, edge, data)) in enumerate(
            items
        ):
            if name == "original":
                img, valid, left, top = target, fg, x, y
            else:
                img = rgb.copy()
                img[edge] = filter_rgb(data[edge], name, a)
                valid, left, top = mask, u, v
            canvas = Image.new("RGB", (54, 48), (63, 73, 77))
            canvas.paste(
                Image.fromarray(img.astype("u1")),
                (int(27 + left), int(6 + top - min(y, v))),
                Image.fromarray(valid),
            )
            pos = (cell * i + 7, cell * j + 48)
            page.paste(canvas.resize((216, 192), Image.Resampling.NEAREST), pos)
            pen.text((pos[0], pos[1] + 196), bank, font=font, fill="#f7d789")
    page.save(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("banks", nargs="+")
    args = parser.parse_args()
    items = []
    with (args.root / "edge-options.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "bank",
                "treatment",
                "strength",
                *[
                    p + k
                    for p in ("train_", "test_")
                    for k in ("mae", "contrast_gap", "brightness_gap", "exact565")
                ],
                "test_pixels",
            ]
        )
        for bank in args.banks:
            rows, example = study(bank, args.root)
            writer.writerows(rows)
            stream.flush()
            if example and bank not in [
                "Crossbowman01",
                "Crossbowman02",
                "Crossbowman04",
                "Crossbowman05",
            ]:
                items.append((bank, example))
            print(bank, min(rows, key=lambda r: r[3]), flush=True)
    sheet(args.root / "edge-options.png", items)
