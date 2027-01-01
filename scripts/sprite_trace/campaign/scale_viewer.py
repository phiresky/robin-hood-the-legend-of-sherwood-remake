"""Refresh an offline animation viewer from the GLBs in a two-scale gallery.

Reuse the original sprite packets, one script per animation, and keep a
single model packet per GLB even when several uniforms share the geometry.
"""

import argparse
import base64
import hashlib
import html
import json
import os
import re
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import unquote

from scripts.sprite_trace.coverage import animations

from scale_gallery import cards

TEMPLATE = Path(__file__).resolve().parents[1] / "viewer" / "index.html"


def portrait_sets(root, names):
    result = {name: {} for name in names}
    if root is not None:
        for index, key in (("index", "Dialogue"), ("hud", "HUD")):
            faces = json.loads((root / (index + ".json")).read_bytes())
            for name in names:
                result[name][key] = [
                    base64.b64encode((root / p).read_bytes()).decode("ascii")
                    for p in faces.get(name, [])
                ]
    return result


def reference(assets, name, key):
    if type(key) is not int or key < 0:
        raise ValueError(f"{name} has invalid action id {key!r}")
    path = assets / name.encode().hex() / f"{key}.js"
    prefix = f"sprites({json.dumps(name)},{key},".encode()
    with path.open("rb") as source:
        if source.read(len(prefix)) != prefix:
            raise ValueError(f"Incorrect sprite packet for {name}, action {key}")
    return path


def model_packet(model, faces, previous, work):
    # Every name has its own portraits. The viewer decodes only the
    # currently selected bank and selects its material variant.
    data = model.read_bytes()
    people = json.dumps(faces, sort_keys=True).encode()
    digest = hashlib.sha256(data)
    digest.update(people)
    header = b"// gallery v1 " + digest.hexdigest().encode() + b"\n"
    if previous.is_file() and previous.stat().st_mtime_ns >= model.stat().st_mtime_ns:
        with previous.open("rb") as src:
            if src.read(len(header)) == header:
                return previous
    path = work / "model.js"
    with path.open("wb") as out:
        out.write(header)
        out.write(
            b"Object.entries(" + people + b').forEach(([name,faces])=>receive(name,"'
        )
        out.write(base64.b64encode(data))
        out.write(b'",faces))\n')
    return path


def install(source, dest, work):
    if dest.exists() and dest.samefile(source):
        return
    temp = work / "next"
    os.link(source, temp)
    temp.replace(dest)


def package(path, group, assets, dest, faces):
    names = [c["name"] for c in group]
    clips = animations(path)
    if set(clips) != set(group[0]["actions"]):
        raise ValueError(f"Gallery and GLB animation lists differ for {path.name}")
    keys = [clip["extras"]["actionId"] for clip in clips.values()]
    if len(set(keys)) != len(keys):
        raise ValueError(f"Duplicate action ID in {path.name}")
    originals = {name: [reference(assets, name, i) for i in keys] for name in names}
    folders = {name: dest / name.encode().hex() for name in names}
    with TemporaryDirectory(dir=dest) as tmp:
        work = Path(tmp)
        src = model_packet(
            path, {n: faces[n] for n in names}, folders[names[0]] / "model.js", work
        )
        for name, folder in folders.items():
            folder.mkdir(exist_ok=True)
            for original in originals[name]:
                install(original, folder / original.name, work)
            install(src, folder / "model.js", work)


def build(root, assets, runtime, portraits=None):
    dest = root / "viewer"
    target = dest / "assets"
    if target.resolve() == assets.resolve():
        raise ValueError("Keep the gallery viewer separate from its reference assets")
    target.mkdir(exist_ok=True, parents=True)
    if assets.stat().st_dev != target.stat().st_dev:
        raise ValueError(
            "Keep the sprite packets and gallery on the same filesystem for hard links"
        )
    items = cards(root)
    groups = defaultdict(list)
    names = [row["name"] for row in items]
    faces = portrait_sets(portraits, names)
    for row in items:
        groups[root / unquote(row["file"])].append(row)
    for path, group in groups.items():
        package(path, group, assets, target, faces)

    options = []
    for name in names:
        label = re.sub(r"([a-z])([A-Z])", r"\1 \2", name)
        options.append(
            f'<option value="{html.escape(name)}" data-path="{name.encode().hex()}">{html.escape(label)}</option>'
        )
    with TemporaryDirectory(dir=dest) as tmp:
        work = Path(tmp)
        for key in ("app.js", "three-license.txt"):
            (work / key).write_bytes((runtime / key).read_bytes())
            (work / key).replace(dest / key)
        page = work / "index.html"
        page.write_text(TEMPLATE.read_text().replace("<!--actors-->", "".join(options)))
        page.replace(dest / page.name)
    return len(items), len(groups)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Two-scale campaign gallery")
    parser.add_argument(
        "assets", type=Path, help="CastViewer/assets with original sprite packets"
    )
    parser.add_argument(
        "runtime", type=Path, help="Viewer with a current app.js and three-license.txt"
    )
    parser.add_argument("--portraits", type=Path)
    banks, models = build(**vars(parser.parse_args()))
    print(f"{banks} sprite sets, {models} embedded models")
