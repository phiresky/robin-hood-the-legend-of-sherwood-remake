"""Refine TakingNet and LeaningOut using sixteen world-aligned silhouette views.

From the campaign work directory, run netfit.py --out net all. Each GLB
keeps the original timing and untouched channels. Each bank patch contains
replacement metadata and fresh sharp PNGs for these two actions only.
The scores.csv rows compare mean intersection over union across all native
facings before and after the fit, excluding blue shadow pixels.
"""

import argparse
import copy
import csv
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.spatial.transform import Rotation

from carryfit import iou, native, rendered, save, solve, subset
from fastbake import Fast, height
from roster import source

ACTIONS = ("TakingNet", "LeaningOut")


def private_keys(m, clip, binary):
    """Duplicate affected channels so shared samplers in other actions stay intact."""
    tracks = {}
    for channel in clip.channels:
        node = m.nodes[channel.target.node].name
        kind = channel.target.path
        if kind == "scale" or (
            kind == "rotation" and node != "Spine02" and channel.target.node in m.ids
        ):
            continue
        sampler = clip.samplers[channel.sampler]
        data = m.get(sampler.output).copy()
        acc = copy.deepcopy(m.a.accessors[sampler.output])
        view = copy.deepcopy(m.a.bufferViews[acc.bufferView])
        view.byteOffset = len(binary)
        view.byteLength = data.nbytes
        binary.extend(data.tobytes())
        acc.bufferView = len(m.a.bufferViews)
        acc.byteOffset = 0
        sampler.output = len(m.a.accessors)
        m.a.bufferViews.append(view)
        m.a.accessors.append(acc)
        tracks[node, kind] = (view, acc, data)
    return tracks


def store(tracks, binary, loop):
    for (_, kind), (view, acc, data) in tracks.items():
        data[-1] = data[0] if loop else data[-2]
        if kind == "rotation":
            for k in range(1, len(data)):
                if data[k] @ data[k - 1] < 0:
                    data[k] *= -1
        if acc.min:
            acc.min = data.min(0).tolist()
        if acc.max:
            acc.max = data.max(0).tolist()
        binary[view.byteOffset : view.byteOffset + view.byteLength] = data.tobytes()


def adjust(tracks, k, world, rig, angle, offset):
    """Rotate the upper body and held equipment together around the spine."""
    hip = world[rig.names["Hips"], :3, :3]
    pivot = world[rig.names["Spine02"], :3, 3]
    parent = next(
        i for i, node in enumerate(rig.nodes) if rig.names["Hips"] in node.children
    )
    basis = world[parent, :3, :3]
    turn = Rotation.from_euler("xy", angle, degrees=True).as_matrix()
    for (node, kind), (_, _, values) in tracks.items():
        if kind == "rotation":
            delta = np.linalg.solve(hip, turn @ hip) if node == "Spine02" else turn
            values[k] = Rotation.from_matrix(
                delta @ Rotation.from_quat(values[k]).as_matrix()
            ).as_quat()
        elif node == "Hips":
            values[k] += np.linalg.solve(basis, offset)
        else:
            values[k] = turn @ (values[k] - pivot) + pivot + offset


def turn_body(m, mat, angle):
    pivot = mat[len(m.ids) + m.names["Spine02"], :3, 3]
    rot = Rotation.from_euler("xy", angle, degrees=True).as_matrix()
    trial = mat.copy()
    for i, node in enumerate(m.nodes):
        if i in m.ids:
            if (
                "Leg" in node.name
                or "Toe" in node.name
                or "Foot" in node.name
                or node.name == "Hips"
            ):
                continue
            j = m.ids.index(i)
        elif node.mesh is not None and node.skin is None:
            j = len(m.ids) + i
        else:
            continue
        trial[j, :3, :3] = rot @ mat[j, :3, :3]
        trial[j, :3, 3] = rot @ (mat[j, :3, 3] - pivot) + pivot
    return trial


def score(actor, mat, desired):
    src = [rendered(f) for f in actor.render(mat)]
    pairs = list(zip(desired, src, strict=True))
    shift = solve(pairs) * 2 / actor.zoom
    trial = mat.copy()
    trial[:, :3, 3] += shift
    return (
        np.mean(
            [
                iou(a, rendered(b))
                for a, b in zip(desired, actor.render(trial), strict=True)
            ]
        ),
        shift,
        np.mean([iou(*pair) for pair in pairs]),
    )


def fit_job(job):
    name, out = job
    root = source(name)
    p = json.loads((root / "manifest.json").read_bytes())["profiles"][0]
    groups = {
        a: sorted(
            [r for r in p["rows"] if r["action"] == a], key=lambda r: r["direction"]
        )
        for a in ACTIONS
    }
    m, doc = subset(Path("models", name + ".glb"), ACTIONS)
    actor = Fast(name, height("Sherif" if name == "sherif" else name), 1, model=m)
    binary = bytearray(m.data)
    folder = out / "banks" / f"Cast {name}.rhs.d"
    frames = folder / "frames"
    frames.mkdir(exist_ok=True, parents=True)
    stats = []
    for action, rows in groups.items():
        if [r["direction"] for r in rows] != list(range(16)):
            raise ValueError(f"{name}/{action}: expected sixteen directions")
        clip = actor.clips[action]
        n = len(rows[0]["frames"])
        mats = list(actor.matrices(action, n))
        targets = [[native(root, p, r, k) for r in rows] for k in range(n)]
        peak = n // 2
        # A single angular correction per action preserves the breathing cycle.
        # Fade it in and out of the pickup so its endpoints retain their stance.
        trials = [(0, 0), (-18, 0), (18, 0), (0, 23), (0, -23), (-30, 0), (30, 0)]

        def objective(angle, ref=mats[peak], target=targets[peak]):
            trial = turn_body(m, ref, angle)
            return score(actor, trial, target)[0] - 0.00035 * sum(map(abs, angle))

        chosen = max(trials, key=objective)
        tracks = private_keys(m, clip, binary)
        before = []
        for k, mat in enumerate(mats):
            w = np.sin(np.pi * k / (n - 1)) if action == "TakingNet" and n > 1 else 1
            angle = np.array(chosen) * w
            baseline, shift, raw = score(actor, mat, targets[k])
            before.append(raw)
            if np.any(angle):
                trial = turn_body(m, mat, angle)
                after, delta, _ = score(actor, trial, targets[k])
                if after >= baseline - 0.01:
                    shift = delta
                    baseline = after
                else:
                    angle *= 0
            if baseline < raw:
                shift *= 0
                angle *= 0
            # A vertical sprite offset moves the whole crop including its shadow.
            # Keep the exported boots grounded by fitting this at bake time.
            shift[1] = 0
            adjust(tracks, k, mat[len(m.ids) :], m, angle, shift)
        store(tracks, binary, clip.extras["loop"])
        m.data = bytes(binary)
        for k, mat in enumerate(actor.matrices(action, n)):
            scores = []
            rendered_frames = list(actor.render(mat))
            outlines = [rendered(frame) for frame in rendered_frames]
            pairs = list(zip(targets[k], outlines, strict=True))
            # The vertical correction is shared across all facings.
            dy = max(
                range(-18, 19), key=lambda y: sum(iou(a, b, (0, y)) for a, b in pairs)
            )
            for d, frame in enumerate(rendered_frames):
                scores.append(iou(*pairs[d], (0, dy)))
                raw, width, h, x, y = frame
                filename = f"net-{action}-{k}-{d}.png"
                Image.frombytes("RGB", (width, h), raw).save(
                    frames / filename, compress_level=1
                )
                rows[d]["frames"][k].update(
                    file=filename,
                    offset_x=p["center_x"] + x,
                    offset_y=p["center_y"] + y + dy,
                )
            stats.append((name, action, k, before[k], np.mean(scores)))
        for r in rows:
            r["path"] = "frames"
    (folder / "patch.json").write_text(json.dumps(groups))
    save(out / "models" / (name + ".glb"), m, doc, binary)
    print(name, np.mean([a[3:] for a in stats], axis=0), flush=True)
    return stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("banks", nargs="+")
    parser.add_argument("--out", type=Path, default=Path("net"))
    parser.add_argument("--jobs", type=int, default=3)
    args = parser.parse_args()
    if (args.out / "models").resolve() == Path("models").resolve():
        parser.error("Choose an output folder separate from the input")
    (args.out / "models").mkdir(exist_ok=True, parents=True)
    roster = json.loads(Path("roster.json").read_text())
    banks = (
        [n for n, item in roster.items() if set(ACTIONS) <= item["actions"].keys()]
        if args.banks == ["all"]
        else args.banks
    )
    if len(set(banks)) != len(banks) or not all(
        n in roster and set(ACTIONS) <= roster[n]["actions"].keys() for n in banks
    ):
        parser.error("Provide unique bank names with both TakingNet and LeaningOut")
    with (
        ThreadPoolExecutor(args.jobs) as pool,
        (args.out / "scores.csv").open("w", newline="") as f,
    ):
        writer = csv.writer(f)
        writer.writerow(["bank", "action", "pose", "before", "after"])
        for rows in pool.map(fit_job, [(n, args.out) for n in banks]):
            writer.writerows(rows)
            f.flush()


if __name__ == "__main__":
    main()
