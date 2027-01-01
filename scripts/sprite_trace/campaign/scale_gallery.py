"""Build the offline two-scale character gallery, with one entry per material.

Index existing cards without a graphics context. Use the optional render mode
from output/cast with the local textures, original sprites and light profiles.
"""

import argparse
import json
import re
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote

GROUPS = ("Outlaws", "Soldiers", "Court & story", "Townspeople")
PARTY = (
    "RobinHood",
    "RobinTown",
    "LadyMarian",
    "LittleJohn",
    "Friar Tuck",
    "WillScarlet",
    "Stuteley",
    "Allan",
    "Scatlock",
    "MerryManA",
    "MerryManB",
    "MerryManC",
    "MerryManStaff",
    "MerryManBow",
)
UNIFORMS = (
    "Soldier",
    "Guard",
    "Archer",
    "Crossbowman",
    "Knight",
    "Officer",
    "Officier",
)


def group(name):
    if name in PARTY:
        return GROUPS[0]
    if name.startswith(UNIFORMS):
        return GROUPS[1]
    if "Civilian" in name or name in (
        "Child",
        "Mendicant",
        "Priest",
        "TaxeCollector",
        "Trainer",
    ):
        return GROUPS[3]
    return GROUPS[2]


def rank(item):
    name = item["name"]
    team = GROUPS.index(item["group"])
    if name in PARTY:
        return team, PARTY.index(name), name
    if len(item["names"]) > 1:
        return team, item["names"].index(name), name
    return team, len(PARTY), name


def safe_name(name):
    if not re.fullmatch(r"[a-zA-Z0-9 _-]+", name):
        raise ValueError(f"Invalid campaign name {name!r}")
    return name


def read_card(root, filename):
    item = json.loads(filename.read_text())
    name = safe_name(item["name"])
    key = safe_name(item["key"])
    if name != filename.stem or name not in item["names"]:
        raise ValueError(f"Unexpected card {filename}")
    if len(item["names"]) != len(set(item["names"])):
        raise ValueError(f"Repeated variant on {key}")
    if item.get("default") is not None and item["default"] not in item["names"]:
        raise ValueError(f"Unknown default variant on {key}")
    if (
        item["clips"] != len(item["actions"])
        or len(set(item["actions"])) != item["clips"]
    ):
        raise ValueError(f"Unexpected clip inventory on {name}")
    if len(item["views"]) != 3 or any(
        v[0] not in item["actions"] for v in item["views"]
    ):
        raise ValueError(f"Unexpected views on {name}")
    if item["views"][0][:2] != item["views"][1][:2]:
        raise ValueError("Front and rear must share the same pose")
    folder = filename.parent
    item["wh"] = json.loads((folder / (name + "-size.json")).read_text())
    if len(item["wh"]) != 2 or any(type(i) is not int or i < 1 for i in item["wh"]):
        raise ValueError(f"Invalid sprite dimensions for {name}")
    item["group"] = group(name)
    item["base"] = "cards/" + quote(name) + "-"
    section = "preview" if item["kind"] == "preview" else "models"
    item["file"] = section + "/" + quote(key) + ".glb"
    model = root / section / (key + ".glb")
    size = model.stat().st_size
    if size != item["size"]:
        raise ValueError(f"Model size changed since {name} was rendered")
    item["mb"] = round(size / (1 << 20), 1)
    viewer = root / "viewer"
    packet = viewer / "assets" / name.encode().hex() / "model.js"
    if (
        (viewer / "index.html").is_file()
        and packet.is_file()
        and packet.stat().st_mtime_ns >= model.stat().st_mtime_ns
    ):
        item["player"] = "viewer/index.html?bank=" + quote(name)
    # A gallery can be refreshed without rebuilding every card. Only expire
    # cached images that belong to a changed entry, including palette edits.
    images = [
        folder / (name + "-" + tail)
        for tail in ("pixels.png", "0.webp", "1.webp", "2.webp")
    ]
    item["rev"] = format(max(p.stat().st_mtime_ns for p in images), "x")
    return item


def cards(root):
    rows = [
        read_card(root, p)
        for p in (root / "cards").glob("*.json")
        if not p.stem.endswith("-size")
    ]
    if not rows:
        raise ValueError("No character cards")
    entries = {r["name"]: r for r in rows}
    for r in rows:
        for name in r["names"]:
            other = entries.get(name)
            if not other or any(
                other.get(k) != r.get(k)
                for k in ("key", "names", "file", "actions", "views", "default")
            ):
                raise ValueError(f"Missing or inconsistent {name!r} in {r['key']}")
    return sorted(rows, key=rank)


def pixel_counts(image, size):
    """Keep the original pixel origin and count each pair at native resolution."""
    import numpy as np

    w, h = size
    if image.size != (16 * w, 4 * h) or image.mode != "RGBA":
        raise ValueError("Expected two rows of sprite pairs with sixteen facings")
    pixels = np.asarray(image).reshape(2, 2, h, 16, w, 4)
    if np.any((pixels[..., 3] != 0) & (pixels[..., 3] != 255)):
        raise ValueError("Sprite comparisons require binary foreground masks")
    a, b = pixels[:, 0], pixels[:, 1]
    original, rendered = a[..., 3] != 0, b[..., 3] != 0
    both = original & rendered
    distance = np.abs(a[..., :3].astype(np.int16) - b[..., :3]).sum(-1)
    counts = [both, original & ~rendered, rendered & ~original, distance * both]
    return np.stack([x.sum(axis=(1, 3)) for x in counts], axis=-1).tolist()


def index(root):
    from PIL import Image

    rows = cards(root)
    for row in rows:
        path = root / "cards" / (row["name"] + "-pixels.png")
        with Image.open(path) as image:
            row["counts"] = pixel_counts(image, row["wh"])
    template = Path(__file__).with_suffix(".html").read_text()
    links = []
    if all("player" in row for row in rows):
        links.append('<a href="viewer/index.html">All animations</a>')
    for path, title in (
        ("coverage.html", "Animation inventory"),
        ("../robin/index.html", "Robin animations"),
        ("../john/index.html", "Little John animations"),
        ("../shoulders/index.html", "Shoulder climb"),
        ("../carry/index.html", "Carrying Robin"),
        ("uniforms.png", "Uniforms"),
        ("../comparison.html", "Earlier versions"),
        ("../assets.html", "Previous library"),
    ):
        if (root / path).is_file():
            links.append(f'<a href="{path}">{title}</a>')
    # Clip names are model metadata. Keep them inside the JSON literal.
    data = json.dumps(rows, separators=(",", ":")).replace("<", "\\u003c")
    html = template.replace("EXTRA_LINKS", "<span>·</span>".join(links)).replace(
        "DATA_JSON", data
    )
    with TemporaryDirectory(dir=root) as tmp:
        path = Path(tmp) / "index.html"
        path.write_text(html)
        path.replace(root / path.name)
    return len(rows), len({item["file"] for item in rows})


def publish(root, src, tmp, names, preview=False):
    """Replace only the finished family, leaving unrelated review files intact."""
    folder = root / "cards"
    bank = root / ("preview" if preview else "models")
    folder.mkdir(exist_ok=True, parents=True)
    bank.mkdir(exist_ok=True)
    dst = bank / src.name
    if not dst.exists() or not src.samefile(dst):
        stage = tmp / src.name
        shutil.copyfile(src, stage)
        stage.replace(dst)
    for name in names:
        for suffix in (
            "-pixels.png",
            "-size.json",
            "-0.webp",
            "-1.webp",
            "-2.webp",
            ".json",
        ):
            path = tmp / (name + suffix)
            path.replace(folder / path.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Self-contained gallery directory")
    parser.add_argument(
        "models",
        type=Path,
        nargs="*",
        help="GLBs to refresh. Omit to rebuild only the index.",
    )
    parser.add_argument(
        "--preview", action="store_true", help="Label this batch as incomplete"
    )
    parser.add_argument("--colors", type=Path, default=Path("../inverse"))
    parser.add_argument("--profiles", type=Path, default=Path("../phase2"))
    args = parser.parse_args()
    args.root.mkdir(parents=True, exist_ok=True)
    if args.models:
        from scale_render import Studio, render_bank

        with Studio() as studio:
            for src in args.models:
                safe_name(src.stem)
                with TemporaryDirectory(dir=args.root) as tmp:
                    names = render_bank(
                        studio, src, Path(tmp), args.colors, args.profiles, args.preview
                    )
                    publish(args.root, src, Path(tmp), names, args.preview)
                    print(src.name, len(names), flush=True)
    rows, banks = index(args.root)
    print(f"{rows} appearances in {banks} files")


if __name__ == "__main__":
    main()
