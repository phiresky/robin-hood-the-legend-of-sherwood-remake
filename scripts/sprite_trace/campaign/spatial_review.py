"""Score exported clips with the native rasterizer and inspect action-held-out color."""

import argparse
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from PIL import Image, ImageDraw

import spatial_color as color
from batches import height
from carryfit import subset
from contour_bake import contour_grade, metrics, packed, suspended_frames
from fastbake import STYLES, Fast
from pixel_cast import read, transform
from pixel_guard import rejected
from reconstruct_pixels import compare, reader
from reconstruct_score import _reference, _rendered
from spatial_pilot import BANK, CLIPS


def review(
    root,
    prior,
    out,
    *,
    whole_bank=False,
    bank=BANK,
    only=None,
    facings=(8,),
    capture=None,
    profile=None,
    paired=False,
):

    dest = out / (bank + ".glb")
    src = root / "models" / dest.name
    actions = set(CLIPS if only is None else only)
    color_trial = not whole_bank and only is None and bank == BANK
    params = read(prior, bank, "light")
    apply = transform(params, read(prior, bank, "surface")["lighting"]["lut"])
    shadow = json.loads(
        (root / "profiles" / ((profile or bank) + ".json")).read_bytes()
    )["shadow"]
    coeff = json.loads((root / "edge" / (bank + ".json")).read_bytes())["coeff"]
    new, _ = subset(dest, ("",) if whole_bank else tuple(actions))
    if whole_bank:
        actions = {a.name for a in new.a.animations} - {"WaitingHidden"}
    f = Fast(bank, height(bank), 1, model=new, style=STYLES[params["style"]])
    verdict = rejected(bank, src, dest)
    print(bank, "guard", verdict, flush=True)
    (out / "guard.json").write_text(json.dumps(verdict))
    with ZipFile(root / "incremental" / (bank + ".zip")) as z:
        rows, get = reader(z)
        allscores = {}
        samples = []
        for a in sorted(actions):
            clip = f.clips[a]
            key = clip.extras["actionId"]
            n = len(clip.extras["frames"])
            scores = np.zeros((2, n, 16, 9))
            W = 92
            H = 98
            fmt = list(facings)
            sheets = [
                Image.new("RGB", (W * min(n, 6), H * 3 * ((n + 5) // 6)), (68, 78, 87))
                for d in fmt
            ]
            sel = {r["direction"]: r for r in rows if r["action"] == a}
            refs = {
                (d, k): _reference(bank, key, d, k) for k in range(n) for d in range(16)
            }
            suspended = suspended_frames(a, refs, n)
            for k, m in enumerate(f.matrices(a, n)):
                hidden = None
                if paired:
                    from paired_depth import cut, occlusion

                    hidden = occlusion(f, m, a, k, root, prior)
                for d, frame in enumerate(
                    f.render(
                        m, shadow=shadow, grounded=False if k in suspended else None
                    )
                ):
                    rgb, mask, x, y = _rendered(apply(frame) if apply else frame)
                    if coeff is not None:
                        rgb = contour_grade.apply(rgb, mask, coeff)
                    if hidden is not None:
                        rgb, mask = cut(rgb, mask, x, y, hidden[d])
                    ref = refs[d, k]
                    u, v, _, pic = get(sel[d], sel[d]["frames"][k])
                    refp = packed(*ref[:2])
                    scores[:, k, d] = (
                        compare(refp, pic, u - ref[2], v - ref[3]),
                        compare(refp, packed(rgb, mask), x - ref[2], y - ref[3]),
                    )
                    if color_trial and k in (0, n // 2, n - 1):
                        yy, xx = np.nonzero(mask)
                        sy, sx = yy + int(y - ref[3]), xx + int(x - ref[2])
                        valid = (
                            (sy >= 0)
                            & (sx >= 0)
                            & (sy < ref[1].shape[0])
                            & (sx < ref[1].shape[1])
                        )
                        valid[valid] = ref[1][sy[valid], sx[valid]]
                        samples.append(
                            (
                                a,
                                d,
                                color.features(rgb, mask)[valid],
                                rgb[mask][valid].astype("f"),
                                ref[0][sy[valid], sx[valid]].astype("f"),
                            )
                        )
                    if capture is not None:
                        capture(
                            a,
                            k,
                            d,
                            clip.extras["frames"],
                            (refp, *ref[2:]),
                            (pic, u, v),
                            (packed(rgb, mask), x, y),
                        )
                    if d in fmt:
                        h, w = pic.shape
                        oldpic = pic.view("u1").reshape(h, w, 4)[:, :, :3].copy()
                        oldpic[pic == 0] = [0, 251, 0]
                        old = (oldpic.tobytes(), w, h, int(u), int(v))
                        sheet = sheets[fmt.index(d)]
                        x0 = k % 6 * W + W // 2
                        y0 = k // 6 * 3 * H + 74
                        for j, (im, ma, xx, yy) in enumerate(
                            [ref, _rendered(old), (rgb, mask, x, y)]
                        ):
                            sheet.paste(
                                Image.fromarray(im),
                                (int(xx) + x0, int(yy) + y0 + H * j),
                                Image.fromarray(ma),
                            )
                        ImageDraw.Draw(sheet).text(
                            (x0 - W // 2 + 2, y0 - 69), str(k), fill="white"
                        )
            for d, sheet in zip(fmt, sheets):
                sheet.resize(
                    (sheet.width * 2, sheet.height * 2), Image.Resampling.NEAREST
                ).save(out / (a + str(d) + ".png"))
            base, trial = [metrics(s.reshape(-1, 9)) for s in scores]
            allscores[a] = scores
            gain = np.array(
                [[metrics([s])["loss"] for s in v.reshape(-1, 9)] for v in scores]
            )
            gain = (gain[0] - gain[1]).reshape(n, 16)
            print(
                a,
                "iou",
                round(base["iou"], 4),
                round(trial["iou"], 4),
                "loss gain",
                round(base["loss"] - trial["loss"], 4),
                "min",
                round(gain.min(), 4),
                "by key",
                gain.mean(1).round(3),
                flush=True,
            )
        combined = np.concatenate(list(allscores.values()), axis=1)
        summary = {}
        for part, indices in [("all", range(16)), ("every_fourth", range(0, 16, 4))]:
            summary[part] = {
                label: metrics(v[:, indices].reshape(-1, 9))
                for label, v in zip(("installed", "trial"), combined, strict=True)
            }
        (out / "summary.json").write_text(json.dumps(summary, indent=2))
        np.savez(out / "scores.npz", **allscores)

        if not color_trial:
            return
        train = [s[2:] for s in samples if s[0] in color.TRAIN and s[1] % 4]
        coeff = color.fit(train)
        results = {}
        for name in sorted(actions - color.TRAIN):
            x, src, dst = [
                np.concatenate(col)
                for col in zip(
                    *(s[2:] for s in samples if s[0] == name and s[1] % 4 == 0),
                    strict=True,
                )
            ]
            new = color.resolve(src, x, coeff)
            results[name] = [
                len(src),
                float(abs(src - dst).mean()),
                float(abs(new - dst).mean()),
                float(abs(src.std(0) - dst.std(0)).mean()),
                float(abs(new.std(0) - dst.std(0)).mean()),
            ]
        print(results)
        (out / "color.json").write_text(
            json.dumps(
                {
                    "coeff": None if coeff is None else coeff.tolist(),
                    "results": results,
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--root", type=Path, default=Path("../phase2"))
    parser.add_argument("--prior", type=Path, default=Path("../inverse"))
    parser.add_argument("--bank", default=BANK, help="Name of the GLB and reference sprite bank")
    parser.add_argument("--whole-bank", action="store_true")
    parser.add_argument("--paired", action="store_true", help="Depth-test lifts and drops")
    args = parser.parse_args()
    review(args.root, args.prior, args.out, bank=args.bank, whole_bank=args.whole_bank, paired=args.paired)
