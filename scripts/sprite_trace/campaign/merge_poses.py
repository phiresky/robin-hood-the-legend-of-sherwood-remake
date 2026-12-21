"""Combine independent animation and sprite patches built against one cast."""

import argparse
import json
import struct
from collections import defaultdict
from pathlib import Path


def read_glb(path):
    raw = path.read_bytes()
    magic, version, length, size, kind = struct.unpack_from("<4sIII4s", raw)
    if (magic, version, length, kind) != (b"glTF", 2, len(raw), b"JSON") or raw[
        24 + size : 28 + size
    ] != b"BIN\0":
        raise ValueError(f"{path}: expected a binary GLB")
    return json.loads(raw[20 : 20 + size]), bytearray(raw[28 + size :])


def write_glb(path, doc, data):
    doc["buffers"][0]["byteLength"] = len(data)
    meta = json.dumps(doc, separators=(",", ":")).encode()
    meta += b" " * (-len(meta) % 4)
    header = struct.pack(
        "<4sIII4s", b"glTF", 2, 28 + len(meta) + len(data), len(meta), b"JSON"
    )
    path.write_bytes(header + meta + struct.pack("<I4s", len(data), b"BIN\0") + data)


def values(doc, data, index):
    acc = doc["accessors"][index]
    view = doc["bufferViews"][acc["bufferView"]]
    if view.get("byteStride") or acc.get("sparse") or acc["componentType"] != 5126:
        raise ValueError("Expected dense float animation keys")
    start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    size = (
        4 * acc["count"] * {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[acc["type"]]
    )
    if start + size > len(data):
        raise ValueError("Truncated animation")
    return data[start : start + size]


def apply(doc, data, path, actions):
    patch, source = read_glb(path)
    if doc["nodes"] != patch["nodes"]:
        raise ValueError(f"{path}: different skeleton")
    original = {a["name"]: a for a in doc["animations"]}
    updated = {a["name"]: a for a in patch["animations"]}
    for name in sorted(actions):
        a, b = original[name], updated[name]
        if a["channels"] != b["channels"] or a["extras"] != b["extras"]:
            raise ValueError(f"{name}: mismatched tracks")
        for old, new in zip(a["samplers"], b["samplers"], strict=True):
            if values(doc, data, old["input"]) != values(
                patch, source, new["input"]
            ) or old.get("interpolation", "LINEAR") != new.get(
                "interpolation", "LINEAR"
            ):
                raise ValueError(f"{name}: changed timeline")
            incoming = values(patch, source, new["output"])
            if incoming == values(doc, data, old["output"]):
                continue
            # Outputs can be shared by multiple clips. Never overwrite their bytes.
            acc = patch["accessors"][new["output"]]
            prev = doc["accessors"][old["output"]]
            if (prev["count"], prev["type"]) != (acc["count"], acc["type"]):
                raise ValueError(f"{name}: changed sample dimensions")
            old["output"] = len(doc["accessors"])
            doc["accessors"].append(
                dict(acc, byteOffset=0, bufferView=len(doc["bufferViews"]))
            )
            doc["bufferViews"].append(
                {"buffer": 0, "byteOffset": len(data), "byteLength": len(incoming)}
            )
            data.extend(incoming)


def changes(root, folder):
    directory = root / "banks" / folder
    path = directory / "patch.json"
    if path.exists():
        return json.loads(path.read_bytes())
    path = directory / "manifest.json"
    groups = defaultdict(list)
    if path.exists():
        for row in json.loads(path.read_bytes())["profiles"][0]["rows"]:
            groups[row["action"]].append(row)
    return groups


def merge(name, patches, out, models, base):
    folder = f"Cast {name}.rhs.d"
    target = out / "banks" / folder
    model = models / (name + ".glb")
    dest = out / "models" / model.name
    jobs = [(root, changes(root, folder)) for root in patches]
    if not any(group for _, group in jobs):
        dest.hardlink_to(model)
        return
    doc, data = read_glb(model)
    manifest = json.loads((base / folder / "manifest.json").read_bytes())
    changed = set()
    rows = manifest["profiles"][0]["rows"]
    (target / "frames").mkdir(parents=True)
    for root, groups in jobs:
        if not groups:
            continue
        if changed.intersection(groups):
            raise ValueError(f"{name}: duplicate action patch")
        apply(doc, data, root / "models" / model.name, groups)
        changed.update(groups)
        for key, batch in groups.items():
            batch = sorted(batch, key=lambda r: r["direction"])
            selected = [i for i, row in enumerate(rows) if row["action"] == key]
            for i, new in zip(selected, batch, strict=True):
                old = rows[i]
                if (old["direction"], old["action"]) != (
                    new["direction"],
                    new["action"],
                ) or new["path"] != "frames":
                    raise ValueError(f"{name}/{key}: incompatible row")
                rows[i] = new
                for frame in new["frames"]:
                    file = frame["file"]
                    if (
                        Path(file).name != file
                        or (base / folder / "frames" / file).exists()
                    ):
                        raise ValueError(f"Expected unique new filename: {file}")
                    src = root / "banks" / folder / "frames" / file
                    dst = target / "frames" / file
                    if not dst.exists():
                        dst.hardlink_to(src)
                    elif not dst.samefile(src):
                        raise ValueError(f"Collision: {file}")
    (target / "manifest.json").write_text(json.dumps(manifest, separators=(",", ":")))
    write_glb(dest, doc, data)
    print(name, *sorted(changed), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("patches", nargs="+", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--models", type=Path, default=Path("models"))
    parser.add_argument("--base", type=Path, default=Path("fitted"))
    args = parser.parse_args()
    (args.out / "models").mkdir(parents=True)
    for path in sorted(args.models.glob("*.glb")):
        if path.stem != "sherif":
            merge(path.stem, args.patches, args.out, args.models, args.base)
    (args.out / "models/sherif.glb").hardlink_to(args.out / "models/Sherif.glb")


if __name__ == "__main__":
    main()
