"""Audit campaign sprite banks and optionally stream an installable overlay ZIP."""

import argparse
import json
import math
import os
import tempfile
import zipfile
from collections import defaultdict
from datetime import date
from io import BytesIO
from pathlib import Path

from patrol import mission_files
from PIL import Image

REPO = Path(__file__).resolve().parents[3]
DATA = Path(os.environ.get("CAST_DATA", REPO / "datadirs/fullgame_gog_hackable/Data"))
TERRAIN = REPO / "mods/multi-team-demos/Data/Levels/Day"
SLOTS = [0, 2, 3, 4, 5, 6]
CONFIG = json.loads((DATA / "Configuration/profile.cpf.json").read_bytes())
BANKS = defaultdict(list)
for family in ("characters", "soldiers", "civilians"):
    for key, profile in CONFIG[family].items():
        BANKS[profile["filename"]].append((family, key, profile["profile_name"]))


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def published(name):
    # The engine indexes archive paths without case distinctions. The two
    # sheriff profiles still need distinct cache keys and bank directories.
    return "Cast Sherif" if name == "Sherif" else name


def bank_dir(folder, name):
    art = folder / f"Cast {name}.rhs.d"
    if name == "sherif" and not art.exists():
        return folder / "Cast Sherif.rhs.d"
    return art


def inspect_bank(name, folder):
    art = bank_dir(folder, name)
    if name == "RobinHood" and folder == Path("fastcompact") and not art.exists():
        art = Path("repaired") / art.name
    manifest = (art / "manifest.json").read_bytes()
    original = DATA / "Characters" / f"{name}.rhs.d/manifest.json"
    reference = json.loads(original.read_bytes())
    (profile,) = reference["profiles"]
    for family, key, expected in BANKS[name]:
        require(profile["name"] == expected, f"{family}/{key} expects {expected}")
    data = json.loads(manifest)
    (generated,) = data["profiles"]
    seen = set()
    entries = 0
    # Only crops, offsets and storage paths may differ. Check the original
    # timing and full row structure even when frames have been deduplicated.
    for row, base in zip(generated["rows"], profile["rows"], strict=True):
        require(row["path"] == "frames", f"{name}: invalid sprite path")
        row["path"] = base["path"]
        for frame, old in zip(row["frames"], base["frames"], strict=True):
            file = frame["file"]
            require(
                file.endswith(".png") and "/" not in file and "\\" not in file, file
            )
            require(
                all(math.isfinite(frame[k]) for k in ("offset_x", "offset_y")), file
            )
            seen.add(file)
            entries += 1
            for key in ("file", "offset_x", "offset_y"):
                frame[key] = old[key]
    require(data == reference, f"{name}: animation metadata changed")
    require(len(seen) == len({n.casefold() for n in seen}), f"{name}: colliding frames")
    return art, manifest, sorted(seen), entries


def metadata():
    require(
        len(BANKS) == 83 and sum(map(len, BANKS.values())) == 102,
        "unexpected GOG roster",
    )
    require(
        len({published(n).casefold() for n in BANKS}) == 83,
        "case-conflicting bank names",
    )
    details = {
        "slug": "campaign-cast-full",
        "title": "Campaign Cast",
        "author": "Character study",
        "page_url": "",
        "uploaded": date.today().strftime("%b %d, %Y"),
        "map": "Croisement01",
        "description": "Replaces 83 character sprite banks across the campaign. Meet the forest patrol in CastPatrol or try six heroes in CastDrill.",
        "tags": ["Hackable", "Sprites"],
        "hackable_missions": ["CastPatrol", "CastDrill"],
    }
    spawns = [
        {
            "position": [1070 + (j % 3) * 160, 1190 + (j // 3) * 140],
            "profile": idx,
            "direction": 7,
        }
        for j, idx in enumerate(SLOTS)
    ]
    level = {
        "title": "Campaign Cast • Drill Field",
        "map_filename": "OpenBattlefield",
        "reveal_all": True,
        "spawn_points": spawns,
        "walkable_polygon": [[80, 80], [2428, 80], [2428, 2428], [80, 2428]],
        "volumes": [],
        "soldiers": [],
        "pcs": [],
    }
    # Keep every other filename intact. In particular RobinTown and RobinHood
    # have identical internal profile names, and soldier identifiers include
    # the bank name. Duplicate # slots continue to resolve to their own stats.
    patch = [
        {"op": "replace", "path": f"/{family}/{key}/filename", "value": published(name)}
        for name, refs in BANKS.items()
        if name != published(name)
        for family, key, _ in refs
    ]

    for path, obj in [
        ("details.json", details),
        ("Data/Levels/CastDrill.level.json", level),
        ("Data/Configuration/profiles.patch.json", patch),
    ]:
        yield path, (json.dumps(obj, indent=2) + "\n").encode()
    for path, payload in mission_files():
        if path != "details.json":
            yield path, payload
    for filename in ("OpenBattlefield.map", "OpenBattlefield.min.png"):
        yield "Data/Levels/Day/" + filename, (TERRAIN / filename).read_bytes()


def concealment(name, manifest):
    """Keep the original leaf pile while the actor is completely concealed."""
    data = json.loads(manifest)
    rows = data["profiles"][0]["rows"]
    if not any(row["action"] == "WaitingHidden" for row in rows):
        return manifest, {}
    folder = DATA / "Characters" / f"{name}.rhs.d"
    source = json.loads((folder / "manifest.json").read_bytes())
    sprites = {}
    for row, base in zip(rows, source["profiles"][0]["rows"], strict=True):
        if row["action"] != "WaitingHidden":
            continue
        require(base["action"] == row["action"], "concealment row mismatch")
        for index, (frame, old) in enumerate(
            zip(row["frames"], base["frames"], strict=True)
        ):
            filename = f"hidden-{row['direction']}-{index}.png"
            with Image.open(folder / base["path"] / old["file"]) as image:
                buf = BytesIO()
                image.convert("RGB").save(buf, format="PNG")
            sprites[filename] = buf.getvalue()
            frame.update(
                file=filename, offset_x=old["offset_x"], offset_y=old["offset_y"]
            )
    return json.dumps(data, separators=(",", ":")).encode(), sprites


def members(folder, patch=None):
    yield from metadata()
    total = 0
    for name in sorted(BANKS):
        changed = patch is not None and (bank_dir(patch, name) / "manifest.json").is_file()
        art, manifest, files, count = inspect_bank(name, patch if changed else folder)
        additions = set(os.listdir(art / "frames")) if changed else set()
        prefix = f"Data/Characters/{published(name)}.rhs.d/"
        manifest, foliage = concealment(name, manifest)
        require(foliage.keys().isdisjoint(files), "foliage filename collision")
        yield prefix + "manifest.json", manifest
        for filename, raw in foliage.items():
            yield prefix + "frames/" + filename, raw
        for filename in files:
            root = bank_dir(folder, name) if changed and filename not in additions else art
            path = root / "frames" / filename
            raw = path.read_bytes()
            with Image.open(BytesIO(raw)) as im:
                require(
                    im.format == "PNG" and im.mode == "RGB", f"invalid sprite {path}"
                )
                im.load()
            yield prefix + "frames/" + filename, raw
        total += count
        print(f"{name}: {count} frames, {len(files)} PNG files", flush=True)
    require(total == 906608, "incomplete campaign")
    print(f"Verified {len(BANKS)} banks, {total} frame entries")


def build(folder, destination, patch=None):
    if destination.exists():
        raise FileExistsError(destination)
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        package = Path(tmp) / destination.name
        with zipfile.ZipFile(package, "x", allowZip64=True) as archive:
            for path, raw in members(folder, patch):
                codec = (
                    zipfile.ZIP_DEFLATED
                    if path.endswith(".json")
                    else zipfile.ZIP_STORED
                )
                archive.writestr(path, raw, compress_type=codec, compresslevel=2)
        with zipfile.ZipFile(package) as check:
            bad = check.testzip()
            require(bad is None, f"archive verification failed at {bad}")
        destination.hardlink_to(package)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--banks", type=Path, default=Path("fastcompact"))
    parser.add_argument(
        "--build", type=Path, metavar="ZIP", help="write a new ZIP after validation"
    )
    parser.add_argument(
        "--patch",
        type=Path,
        help="Merged manifests and additional frames from merge_poses.py",
    )
    args = parser.parse_args()
    if args.build:
        build(args.banks, args.build, args.patch)
    else:
        for _ in members(args.banks, args.patch):
            pass


if __name__ == "__main__":
    main()
