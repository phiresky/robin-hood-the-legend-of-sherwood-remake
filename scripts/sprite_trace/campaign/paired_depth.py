"""Compare synchronized carrier and passenger sprites with depth compositing."""

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

from carryfit import subset
from contour_bake import contour_grade
from fastbake import STYLES, Fast, height
from inverse_lift import LIFT as OTHER
from lift_john import LIFT
from pixel_cast import read, transform
from reconstruct_color import _projector
from reconstruct_score import _reference, _rendered
from sequence_pair import RAISE

SIDE = 192


def depth(fast, matrix):
    result = np.empty((16, SIDE, SIDE), "f")
    matrices = np.ascontiguousarray(matrix, "f")
    _projector().project_depth(
        len(fast.v),
        len(fast.faces),
        fast.v.ctypes.data,
        fast.faces.ctypes.data,
        fast.bones.ctypes.data,
        fast.weights.ctypes.data,
        matrices.ctypes.data,
        fast.zoom / 2,
        SIDE,
        result.ctypes.data,
    )
    return result


def canvas(rgb, mask, x, y):
    image = np.zeros((SIDE, SIDE, 4), "u1")
    row, col = np.nonzero(mask)
    dst = (row + int(y) + SIDE // 2, col + int(x) + SIDE // 2)
    if any(v.min() < 0 or v.max() >= SIDE for v in dst):
        raise ValueError("Sprite outside paired canvas")
    image[dst[0], dst[1], :3] = rgb[mask]
    image[dst[0], dst[1], 3] = 255
    return image


def frames(path, action, root, prior):
    bank = path.stem
    actor, _ = subset(path, (action,))
    params = read(prior, bank, "light")
    apply = transform(params, read(prior, bank, "surface")["lighting"]["lut"])
    coeff = json.loads((root / "edge" / (bank + ".json")).read_bytes())["coeff"]
    fast = Fast(bank, height(bank), 1, model=actor, style=STYLES[params["style"]])
    clip = fast.clips[action]
    for k, m in enumerate(fast.matrices(action, len(clip.extras["frames"]))):
        z = depth(fast, m)
        rows = []
        for d, frame in enumerate(fast.render(m)):
            rgb, mask, x, y = _rendered(apply(frame) if apply else frame)
            if coeff is not None:
                rgb = contour_grade.apply(rgb, mask, coeff)
            ref = canvas(*_reference(bank, clip.extras["actionId"], d, k))
            rows.append((ref, canvas(rgb, mask, x, y), z[d]))
        yield rows


def combine(a, b, hide=False):
    return np.where(((b[:, :, 3] > 0) & ~np.asarray(hide))[:, :, None], b, a)


def run(src, out, root, prior):
    out.mkdir(exist_ok=True, parents=True)
    stats = {}
    for actor, action in (("LittleJohn", LIFT), ("MerryManC", OTHER)):
        data = []
        boards = []
        gains = np.zeros(26)
        carrier = frames(root / "models" / (actor + ".glb"), RAISE, root, prior)
        passenger = frames(src, action, root, prior)
        for c, p in zip(carrier, passenger, strict=True):
            column = []
            for d, (a, ac, az) in enumerate(c):
                b, bc, bz = p[(d - 4) % 16]
                ref = combine(a, b)
                flat = combine(ac, bc)
                hide = (ac[:, :, 3] > 0) & (az > bz) & (bz > -1e8)
                joint = combine(ac, bc, hide)
                common = (ref[:, :, 3] > 0) & (flat[:, :, 3] > 0)
                region = common & hide & (bc[:, :, 3] > 0)

                def error(im, mask, ref=ref):
                    return np.abs(im[mask, :3].astype(float) - ref[mask, :3]).sum()

                delta = (az[region] - bz[region]).clip(0, 25).astype(int)

                def differences(rgb, region=region, ref=ref):
                    return np.abs(rgb[region, :3].astype(float) - ref[region, :3]).sum(
                        1
                    )

                gains += np.bincount(
                    delta,
                    weights=differences(flat) - differences(joint),
                    minlength=len(gains),
                )
                data.append(
                    (
                        common.sum(),
                        region.sum(),
                        error(flat, common),
                        error(joint, common),
                        error(flat, region),
                        error(joint, region),
                    )
                )
                if d in (0, 4, 8, 12):
                    tiles = []
                    for im in (ref, flat, joint):
                        rgb = np.where(
                            im[:, :, 3:] > 0, im[:, :, :3], np.array([60, 72, 80], "u1")
                        )
                        tiles.append(rgb[10:122, 40:152])
                    column.append(np.concatenate(tiles))
            boards.append(np.concatenate(column))
        n, r, f, j, fr, jr = np.sum(data, axis=0)
        if not n or not r:
            raise ValueError(f"{actor}: no paired overlap samples")
        stats[actor] = {
            "views": len(data),
            "margin_gain": np.cumsum(gains[::-1])[::-1].tolist(),
            "changed": int(r),
            "flat": f / (n * 3),
            "depth": j / (n * 3),
            "overlap_flat": fr / (r * 3),
            "overlap_depth": jr / (r * 3),
        }
        print(actor, stats[actor]["flat"], stats[actor]["depth"], flush=True)
        im = Image.fromarray(np.concatenate(boards, axis=1))
        im.resize((im.width * 2, im.height * 2), Image.Resampling.NEAREST).save(
            out / (actor + ".png")
        )
    (out / "pair.json").write_text(json.dumps(stats, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--root", type=Path, default=Path("../phase2"))
    p.add_argument("--prior", type=Path, default=Path("../inverse"))
    a = p.parse_args()
    run(a.src, a.out, a.root, a.prior)
