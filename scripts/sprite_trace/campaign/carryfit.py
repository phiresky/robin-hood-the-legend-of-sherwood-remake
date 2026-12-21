"""Fit lifted, carried and dropped clips in the carrier's reference frame.

Run from the campaign staging directory with "all --out lift/build".
The source models/ and sharp/ stay unchanged. Re-run with --merge-only
to assemble fitted/ after more sharp banks complete. Treat fitted/ and
fitted-models/ as read-only since unchanged files are hard links.
"""

import argparse
import copy
import json
import os
import struct
from pathlib import Path

import numpy as np
import pygltflib as g
from fastbake import Fast, height
from PIL import Image
from roster import source
from skin import Actor

PREFIXES = ("BeingLifted", "BeingDropped", "BeingCarried")


def subset(path, prefixes=PREFIXES):
    """Parse only the affected clips while retaining the full JSON for export."""
    raw = path.read_bytes()
    magic, version, length, size, kind = struct.unpack_from("<4sIII4s", raw)
    if (magic, version, length, kind) != (b"glTF", 2, len(raw), b"JSON"):
        raise ValueError(f"{path}: invalid GLB header")
    if raw[size + 24 : size + 28] != b"BIN\0":
        raise ValueError(f"{path}: expected an embedded binary buffer")
    doc = json.loads(raw[20 : 20 + size])
    clips = [a for a in doc["animations"] if a["name"].startswith(prefixes)]
    reduced = {**doc, "animations": clips, "accessors": [], "bufferViews": []}
    model = g.GLTF2.from_json(json.dumps(reduced), infer_missing=True)
    model.accessors = [g.Accessor(**a) for a in doc["accessors"]]
    model.bufferViews = [g.BufferView(**v) for v in doc["bufferViews"]]
    model.set_binary_blob(raw[size + 28 :])
    return Actor(model), doc


def save(path, m, doc, binary):
    doc["buffers"][0]["byteLength"] = len(binary)
    for k in ("accessors", "bufferViews"):
        for x in getattr(m.a, k)[len(doc[k]) :]:
            doc[k].append(
                {
                    key: val
                    for key, val in x.to_dict().items()
                    if val is not None and val != [] and val != {}
                }
            )
    clips = {a.name: a for a in m.a.animations}
    for clip in doc["animations"]:
        if clip["name"] in clips:
            for a, b in zip(
                clip["samplers"], clips[clip["name"]].samplers, strict=True
            ):
                a["output"] = b.output
    meta = json.dumps(doc, separators=(",", ":")).encode()
    meta += b" " * (-len(meta) % 4)
    content = (
        struct.pack(
            "<4sIII4s", b"glTF", 2, 28 + len(meta) + len(binary), len(meta), b"JSON"
        )
        + meta
        + struct.pack("<I4s", len(binary), b"BIN\0")
        + binary
    )
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(content)
    tmp.replace(path)


# Project translations using the game's facing convention. All views share
# one world-space offset, so the model stays attached when the carrier turns.
ANGLE = (8 - np.arange(16)) * np.pi / 8
C, S = np.cos(ANGLE), np.sin(ANGLE)
SP, CP = np.sin(np.deg2rad(33)), np.cos(np.deg2rad(33))
P = np.stack(
    [np.c_[C, C * 0, S], np.c_[-SP * S, np.full(16, -CP), SP * C]], axis=1
).reshape(-1, 3)
INV = np.linalg.pinv(P)


def outline(rgb, x, y):
    mask = ~(((rgb == [0, 251, 0]).all(2)) | ((rgb == [0, 0, 255]).all(2)))
    v, u = np.nonzero(mask)
    if not len(u):
        raise ValueError("Empty carry silhouette")
    return mask, x, y, np.array([u.mean() + x, v.mean() + y]), len(u)


def rendered(frame):
    raw, w, h, x, y = frame
    return outline(np.frombuffer(raw, "u1").reshape(h, w, 3), x, y)


def native(bank, profile, row, k):
    f = row["frames"][k]
    with Image.open(bank / row["path"] / f["file"]) as image:
        a = np.array(image.convert("RGB"))
    return outline(
        a,
        round(f["offset_x"] - profile["center_x"]),
        round(f["offset_y"] - profile["center_y"]),
    )


def iou(a, b, offset=(0, 0)):
    old, x, y, _, n = a
    new, l, t, _, m = b
    dx, dy = l - x + offset[0], t - y + offset[1]
    x, y = max(0, dx), max(0, dy)
    w = min(old.shape[1], new.shape[1] + dx) - x
    h = min(old.shape[0], new.shape[0] + dy) - y
    if w <= 0 or h <= 0:
        return 0.0
    common = np.count_nonzero(
        old[y : y + h, x : x + w] & new[y - dy : y + h - dy, x - dx : x + w - dx]
    )
    return common / (n + m - common)


def solve(pairs):
    centers = np.concatenate([a[3] - b[3] for a, b in pairs])
    offset = INV @ centers
    memo = [{} for _ in pairs]

    def score(world):
        total = 0.0
        for d, (u, v) in enumerate(
            np.rint(P @ world).reshape(-1, 2).astype(int).tolist()
        ):
            if (u, v) not in memo[d]:
                memo[d][u, v] = iou(*pairs[d], (u, v))
            total += memo[d][u, v]
        return total / 16

    # A long polearm can displace the centroid. Refine in projected pixels
    # and keep the original position if no tested correction improves it.
    best = max((offset, np.zeros(3)), key=score)
    for step in (2.0, 1.0, 0.5):
        for axis in np.eye(3):
            best = max((best, best + step * axis, best - step * axis), key=score)
    return best


def translate(m, clip, offsets, binary):
    """Make private translation accessors since other clips may share keys."""
    doc = m.a
    parents = {j: i for i, node in enumerate(doc.nodes) for j in node.children}
    bind = m.transforms()
    for channel in clip.channels:
        if channel.target.path != "translation":
            continue
        node = channel.target.node
        parent = parents.get(node)
        if parent is not None and doc.nodes[node].name != "Hips":
            raise ValueError("Expected unparented accessory tracks")
        basis = bind[parent, :3, :3] if parent is not None else np.eye(3)
        sampler = clip.samplers[channel.sampler]
        data = m.get(sampler.output).copy()
        delta = np.linalg.solve(basis, np.asarray(offsets).T).T
        data += np.vstack([delta, delta[-1]])
        acc = copy.deepcopy(doc.accessors[sampler.output])
        view = copy.deepcopy(doc.bufferViews[acc.bufferView])
        binary.extend(bytes(-len(binary) % 4))
        view.byteOffset = len(binary)
        view.byteLength = data.nbytes
        binary.extend(data.tobytes())
        acc.bufferView = len(doc.bufferViews)
        acc.byteOffset = 0
        if acc.min:
            acc.min = data.min(0).tolist()
        if acc.max:
            acc.max = data.max(0).tolist()
        sampler.output = len(doc.accessors)
        doc.bufferViews.append(view)
        doc.accessors.append(acc)


def fit(name, out, threads=2):
    bank = source(name)
    data = json.loads((bank / "manifest.json").read_bytes())
    profile = data["profiles"][0]
    groups = {}
    for row in profile["rows"]:
        if row["action"].startswith(PREFIXES):
            groups.setdefault(row["action"], []).append(row)
    if not groups:
        return
    directory = out / "models"
    directory.mkdir(exist_ok=True, parents=True)
    dest = directory / (name + ".glb")
    if dest.exists() or dest.resolve() == Path("models", dest.name).resolve():
        raise FileExistsError(dest)
    folder = out / f"Cast {name}.rhs.d"
    frames = folder / "frames"
    frames.mkdir(parents=True, exist_ok=True)
    m, doc = subset(Path("models", name + ".glb"))
    actor = Fast(name, height(name), threads, model=m)
    m = actor.m
    binary = bytearray(m.data)
    cache = {}
    summary = []
    for action, rows in groups.items():
        rows.sort(key=lambda row: row["direction"])
        if [r["direction"] for r in rows] != list(range(16)):
            raise ValueError(f"{name}/{action}: expected sixteen views")
        offsets = []
        for k, mat in enumerate(actor.matrices(action, len(rows[0]["frames"]))):
            key = (
                mat[actor.used].tobytes(),
                tuple(
                    (r["frames"][k]["offset_x"], r["frames"][k]["offset_y"])
                    for r in rows
                ),
            )
            desired = [native(bank, profile, row, k) for row in rows]
            # Pickup, transport and release share contact frames.
            if key not in cache:
                old = [rendered(frame) for frame in actor.render(mat)]
                pairs = list(zip(desired, old, strict=True))
                shift = solve(pairs) * 2 / actor.zoom
                trial = mat.copy()
                trial[:, :3, 3] += shift
                updated = list(actor.render(trial))
                before = np.mean([iou(*q) for q in pairs])
                after = np.mean(
                    [iou(a, rendered(f)) for a, f in zip(desired, updated, strict=True)]
                )
                if after < before:
                    shift = np.zeros(3)
                    updated = list(actor.render(mat))
                    after = before
                files = []
                for d, (raw, w, h, x, y) in enumerate(updated):
                    filename = f"carry-{len(cache)}-{d}.png"
                    Image.frombytes("RGB", (w, h), raw).save(
                        frames / filename, compress_level=1
                    )
                    files.append((filename, x, y))
                cache[key] = shift, files, before, after
            shift, files, before, after = cache[key]
            offsets.append(shift)
            summary.append((before, after))
            for r, (filename, x, y) in zip(rows, files, strict=True):
                r["frames"][k].update(
                    file=filename,
                    offset_x=profile["center_x"] + x,
                    offset_y=profile["center_y"] + y,
                )
        translate(m, actor.clips[action], offsets, binary)
    for rows in groups.values():
        for row in rows:
            row["path"] = "frames"
    tmp = folder / "patch.tmp"
    tmp.write_text(json.dumps(groups))
    tmp.replace(folder / "patch.json")
    save(dest, m, doc, binary)
    print(name, len(summary), np.mean(summary, axis=0), flush=True)


def merge(
    name, out, base=Path("sharp"), target=Path("fitted"), models=Path("fitted-models")
):
    folder = f"Cast {name}.rhs.d"
    src = base / folder
    dst = target / folder
    patch = out / folder / "patch.json"
    updated = out / "models" / (name + ".glb")
    if name == "Mendicant":
        updated = Path("models") / (name + ".glb")
    elif not patch.exists() or not updated.exists():
        return False
    models.mkdir(exist_ok=True, parents=True)
    for n in [name, "sherif"] if name == "Sherif" else [name]:
        model = models / (n + ".glb")
        if not model.exists():
            os.link(updated, model)
    if (dst / "manifest.json").exists():
        return True
    if not (src / "manifest.json").exists():
        return False
    data = json.loads((src / "manifest.json").read_bytes())
    changed = json.loads(patch.read_bytes()) if patch.exists() else {}
    (dst / "frames").mkdir(exist_ok=True, parents=True)
    profile = data["profiles"][0]
    for i, r in enumerate(profile["rows"]):
        action = r["action"]
        root = src
        if action in changed:
            root = out / folder
            r = changed[action][r["direction"]]
            profile["rows"][i] = r
        for f in r["frames"]:
            dest = dst / "frames" / f["file"]
            if not dest.exists():
                os.link(root / "frames" / f["file"], dest)
    tmp = dst / "manifest.tmp"
    tmp.write_text(json.dumps(data))
    tmp.replace(dst / "manifest.json")
    print("assembled", name, flush=True)
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("banks", nargs="+")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--merge-only", action="store_true")
    args = parser.parse_args()
    banks = (
        sorted(
            p.stem
            for p in Path("models").glob("*.glb")
            if not p.stem.startswith("Knight") and p.stem != "sherif"
        )
        if args.banks == ["all"]
        else args.banks
    )
    for name in banks:
        if not args.merge_only and not (args.out / "models" / (name + ".glb")).exists():
            fit(name, args.out)
        if not merge(name, args.out):
            print("pending", name, flush=True)
