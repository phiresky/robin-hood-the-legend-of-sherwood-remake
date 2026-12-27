"""Fit the carried spear to the shared Guard B sprite trace without moving the carrier."""

import json
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np
from armfit import align
from batches import height
from carryfit import subset
from fastbake import STYLES, Fast
from PIL import Image
from pixel_cast import read, transform
from repair_cast import refit
from repair_guards import observations
from repair_mounted import _dimensions, _hand
from scipy.spatial.transform import Rotation

LIFT = "BeingLiftedPeasantC"
CARRY = "BeingCarriedPeasantC"
DROP = "BeingDroppedPeasantC"
ACTIONS = (LIFT, CARRY, DROP)


def fit(bank, clip, actor, tr, original):
    bind, h, px = _dimensions(actor, bank)
    trace = observations("Guard B00", LIFT)
    for k, i in enumerate({LIFT: [0, 1, 2], CARRY: [2], DROP: [2, 1, 0]}[clip.name]):
        center, axis, span, _ = trace[i]
        if abs(span - 66) > 3:
            raise ValueError("Spear length mismatch")
        world = actor.transforms({key: v[k] for key, v in tr.items()})
        # The spearhead is on the long side of the grip. Track the same
        # physical end through lifting, support and the reversed drop.
        if i == 0:
            old = Rotation.from_quat(original["Pole", "rotation"][k]).as_matrix()[:, 1]
            center = original["Pole", "translation"][k] * px + old * 4.625
            axis = -old
        else:
            for side, distance in (("Left", 4), ("Right", 20)):
                target = (center + distance * axis) / px
                shoulder, arm, fore, hand = [
                    actor.names[side + j]
                    for j in ("Shoulder", "Arm", "ForeArm", "Hand")
                ]
                pivot = world[shoulder, :3, 3]
                start = world[arm, :3, 3]
                reach = (
                    np.linalg.norm(bind[arm, :3, 3] - bind[fore, :3, 3])
                    + np.linalg.norm(bind[fore, :3, 3] - bind[hand, :3, 3])
                    + 0.030 * h
                )
                if np.linalg.norm(target - start) > reach:
                    swing = Rotation.from_matrix(
                        align(start - pivot, target - pivot)
                    ).as_rotvec()
                    unit = swing / max(np.linalg.norm(swing), 1e-8)
                    lo, hi = 0.0, min(np.linalg.norm(swing), 0.92)
                    for _ in range(12):
                        mid = (hi + lo) / 2
                        if (
                            np.linalg.norm(
                                target
                                - pivot
                                - Rotation.from_rotvec(unit * mid).apply(start - pivot)
                            )
                            > reach
                        ):
                            lo = mid
                        else:
                            hi = mid
                    q = tr[side + "Shoulder", "rotation"]
                    parent = (
                        world[shoulder, :3, :3] @ Rotation.from_quat(q[k]).as_matrix().T
                    )
                    q[k] = Rotation.from_matrix(
                        np.linalg.solve(
                            parent,
                            Rotation.from_rotvec(unit * hi).as_matrix()
                            @ world[shoulder, :3, :3],
                        )
                    ).as_quat()
                    world = actor.transforms({key: v[k] for key, v in tr.items()})
                _hand(actor, bind, world, h, tr, k, side, target)
        tr["Pole", "translation"][k] = (center - 4.625 * axis) / px
        tr["Pole", "rotation"][k] = Rotation.from_matrix(
            align(np.array([0, 1.0, 0]), axis)
        ).as_quat()


def render(bank, root, out):
    if not bank.startswith("Guard B"):
        raise ValueError(bank)
    for folder in ("models", "incremental", "patch"):
        (out / folder).mkdir(exist_ok=True, parents=True)
    name = bank + ".glb"
    dest = out / "models" / name
    refit(root / "models" / name, dest, only=ACTIONS, hook=fit)
    actor, _ = subset(dest, ACTIONS)
    params = read(root, bank, "light")
    shadow = read(root, bank, "fit")["shadow"]
    curve = transform(params, params["lut"])
    raster = Fast(bank, height(bank), 1, model=actor, style=STYLES[params["style"]])
    folder = f"Cast {bank}.rhs.d"
    manifest = json.loads((root / "patch" / folder / "manifest.json").read_bytes())
    profile = manifest["profiles"][0]
    images = {}
    for action in ACTIONS:
        rows = [r for r in profile["rows"] if r["action"] == action]
        for k, matrix in enumerate(raster.matrices(action, len(rows[0]["frames"]))):
            for d, frame in enumerate(raster.render(matrix, shadow=shadow)):
                data, w, h, x, y = curve(frame) if curve else frame
                # During a synchronized lift the carrier owns the ground shadow.
                pixels = np.frombuffer(data, "u1").reshape(h, w, 3).copy()
                pixels[(pixels == [0, 0, 255]).all(2)] = [0, 251, 0]
                f = rows[d]["frames"][k]
                filename = f"lift-{action}-{d}-{k}.png"
                f.update(
                    file=filename,
                    offset_x=profile["center_x"] + x,
                    offset_y=profile["center_y"] + y,
                )
                raw = BytesIO()
                Image.fromarray(pixels).save(raw, format="PNG")
                images[filename] = raw.getvalue()
    patch = out / "patch" / folder
    (patch / "frames").mkdir(exist_ok=True, parents=True)
    (patch / "manifest.json").write_text(json.dumps(manifest))
    for filename, data in images.items():
        (patch / "frames" / filename).write_bytes(data)
    with (
        ZipFile(root / "incremental" / (bank + ".zip")) as z,
        ZipFile(out / "incremental" / (bank + ".zip"), "w") as new,
    ):
        path = z.namelist()[0]
        packaged = json.loads(z.read(path))
        for r, q in zip(packaged["profiles"][0]["rows"], profile["rows"], strict=True):
            if r["action"] in ACTIONS:
                r.update(q)
        new.writestr(path, json.dumps(packaged), ZIP_DEFLATED)
        prefix = path.removesuffix("manifest.json") + "frames/"
        for fn in sorted(
            {f["file"] for r in packaged["profiles"][0]["rows"] for f in r["frames"]}
        ):
            new.writestr(
                prefix + fn, images[fn] if fn in images else z.read(prefix + fn)
            )


if __name__ == "__main__":
    import sys

    for b in sys.argv[3:]:
        render(b, Path(sys.argv[1]), Path(sys.argv[2]))
