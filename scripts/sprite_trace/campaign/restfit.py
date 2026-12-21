"""Align seated and tied actors to sprite contact positions in sixteen views."""

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

from carryfit import CP, iou, native, rendered, save, solve, subset, translate
from fastbake import Fast, height
from roster import banks, source

REST = (
    "BeingTied",
    "Sitting",
    "TransitionWaitingUprightSitting",
    "TransitionSittingWaitingUpright",
)


def fit(name, dest):
    bank = source(name)
    profile = json.loads((bank / "manifest.json").read_bytes())["profiles"][0]
    groups = {
        key: sorted(
            [r for r in profile["rows"] if r["action"] == key],
            key=lambda r: r["direction"],
        )
        for key in REST
    }
    if not any(groups.values()):
        return
    m, doc = subset(Path("models", name + ".glb"), REST)
    actor = Fast(name, height(name), 2, model=m)
    binary = bytearray(m.data)
    patch = {}
    root = dest / "banks" / f"Cast {name}.rhs.d"
    seat = None
    for key, rows in groups.items():
        if not rows:
            continue
        count = len(rows[0]["frames"])
        if key.startswith("Transition") and seat is None:
            continue
        shifts = []
        scores = []
        pictures = []
        for k, mat in enumerate(actor.matrices(key, count)):
            truth = [native(bank, profile, row, k) for row in rows]
            pairs = list(zip(truth, map(rendered, actor.render(mat)), strict=True))
            if key.startswith("Transition"):
                phase = k / max(1, count - 1)
                if key.startswith("TransitionSitting"):
                    phase = 1 - phase
                shift = seat[0] * phase
                anchor = round(seat[1] * phase)
            else:
                # The seat and floor constrain height. Keep the whole body
                # together and fit horizontal position in world space.
                offset = solve(pairs)
                # A sprite's vertical anchor can differ even when the mesh
                # already rests on the floor. Keep the GLB grounded.
                anchor = round(float(np.clip(-offset[1] * CP, -10, 10)))
                offset[1] = 0
                shift = offset * 2 / actor.zoom
            trial = mat.copy()
            trial[:, :3, 3] += shift
            frames = [
                (raw, w, h, x, y + anchor) for raw, w, h, x, y in actor.render(trial)
            ]
            before = np.mean([iou(*q) for q in pairs])
            after = np.mean(
                [iou(a, rendered(f)) for a, f in zip(truth, frames, strict=True)]
            )
            scores.append([before, after])
            pictures.append(frames)
            shifts.append(shift)
        pre, post = np.mean(scores, axis=0)
        if post < pre + 0.005 or min(b - a for a, b in scores) < -0.035:
            continue
        if key == "Sitting":
            seat = shifts[0], anchor
        translate(m, actor.clips[key], shifts, binary)
        (root / "frames").mkdir(exist_ok=True, parents=True)
        for k, frames in enumerate(pictures):
            for d, (raw, w, h, x, y) in enumerate(frames):
                filename = f"rest-{key}-{k}-{d}.png"
                Image.frombytes("RGB", (w, h), raw).save(
                    root / "frames" / filename, compress_level=1
                )
                rows[d]["path"] = "frames"
                rows[d]["frames"][k].update(
                    file=filename,
                    offset_x=profile["center_x"] + x,
                    offset_y=profile["center_y"] + y,
                )
        patch[key] = rows
        print(name, key, pre, post, flush=True)
    if patch:
        (dest / "models").mkdir(exist_ok=True, parents=True)
        save(dest / "models" / (name + ".glb"), m, doc, binary)
        (root / "patch.json").write_text(json.dumps(patch))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("names", nargs="*")
    args = parser.parse_args()
    for who in args.names or sorted(banks):
        if who != "sherif" and not who.startswith("Knight"):
            fit(who, args.out)
