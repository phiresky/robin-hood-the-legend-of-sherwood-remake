"""Audit unpacked campaign character banks and matching named GLB animations."""
import argparse
import csv
import json
import struct
from collections import defaultdict
from pathlib import Path


def animations(path):
    if not path.exists():
        return {}
    with path.open("rb") as stream:
        magic, version, size, length, kind = struct.unpack("<4sIII4s", stream.read(20))
        if (magic, version, size, kind) != (b"glTF", 2, path.stat().st_size, b"JSON"):
            raise ValueError(f"{path}: invalid GLB header")
        doc = json.loads(stream.read(length))
    if not doc.get("skins") or not any("skin" in node for node in doc["nodes"]):
        raise ValueError(f"{path}: no skinned model")
    clips = {}
    for clip in doc["animations"]:
        name = clip["name"]
        if name in clips or not clip["channels"]:
            raise ValueError(f"{path}: duplicate or empty clip {name}")
        clips[name] = clip
    return clips


def audit(data, models):
    config = json.loads((data / "Configuration/profile.cpf.json").read_text())
    banks = defaultdict(list)
    for family in ("characters", "soldiers", "civilians"):
        for key, entry in config[family].items():
            banks[entry["filename"]].append(f"{family}/{key}")
    for bank, profiles in sorted(banks.items()):
        source = data / "Characters" / (bank + ".rhs.d") / "manifest.json"
        profile, = json.loads(source.read_text())["profiles"]
        rows = defaultdict(list)
        for row in profile["rows"]:
            rows[row["action"]].append(row)
        clips = animations(models / (bank + ".glb"))
        for action, views in rows.items():
            views.sort(key=lambda r: r["direction"])
            first = views[0]
            count = len(first["frames"])
            if len(views) < 16 or len(views) % 16 or not count:
                raise ValueError(f"{bank}/{action}: incomplete facing set")
            for direction, row in enumerate(views):
                if (row["direction"], row["action_id"], len(row["frames"])) != (
                    direction, first["action_id"], count
                ):
                    raise ValueError(f"{bank}/{action}: inconsistent row {direction}")
            clip = clips.pop(action, None)
            status = "missing"
            if clip:
                status = "named"
                meta = clip.get("extras", {})
                if "frames" in meta:
                    frames = [[f["delay"], f["distance"], f["sound_id"]] for f in first["frames"]]
                    if (meta["frames"], meta["actionId"], meta["actionDone"]) != (
                        frames, first["action_id"], first["action_done"]
                    ):
                        raise ValueError(f"{bank}/{action}: clip metadata mismatch")
                    status = "metadata matched"
            yield {
                "bank": bank, "profiles": " | ".join(profiles),
                "action": action, "id": first["action_id"], "views": len(views),
                "poses": count, "entries": count * len(views), "glb": status,
            }
        if clips:
            raise ValueError(f"{bank}: unknown clips {sorted(clips)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("models", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rows = list(audit(args.data, args.models))
    with args.output.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    print(len({row["bank"] for row in rows}), "banks")
    print(sum(row["glb"] != "missing" for row in rows), "of", len(rows), "named clips")
    print(sum(row["entries"] for row in rows), "directional frame entries")


if __name__ == "__main__":
    main()
