"""Bundle named campaign GLBs and enlarged reference frames for offline viewing."""
import argparse
import base64
import html
import json
import os
import re
import shutil
import subprocess
from collections import defaultdict
from pathlib import Path

from coverage import animations

TEMPLATE = Path(__file__).parent / "viewer"


def encode(path):
    return base64.b64encode(path.read_bytes()).decode("ascii")


def pack(model, data, output, portraits):
    name = model.stem
    folder = output / "assets" / name.encode().hex()
    folder.mkdir(parents=True, exist_ok=True)
    bank = data / "Characters" / (name + ".rhs.d")
    profile, = json.loads((bank / "manifest.json").read_text())["profiles"]
    actions = defaultdict(dict)
    for row in profile["rows"]:
        views = actions[row["action"]]
        direction = row["direction"]
        if direction in views:
            raise ValueError(f"{name}: duplicate facing {direction}")
        views[direction] = row
    clips = animations(model)
    if not clips:
        raise ValueError(f"{model}: no clips")
    keys = set()
    for action, clip in clips.items():
        key = clip["extras"]["actionId"]
        if not isinstance(key, int) or key in keys:
            raise ValueError(f"{model}: invalid or duplicate ID {key}")
        keys.add(key)
        views = actions[action]
        frames = []
        # The game-facing dial covers the primary 16 directions.
        for direction in range(16):
            row = views[direction]
            if row["action_id"] != key or len(row["frames"]) != len(clip["extras"]["frames"]):
                raise ValueError(f"{model}: mismatched action or frame count for {action}")
            frames.append([
                [f["offset_x"] - profile["center_x"], f["offset_y"] - profile["center_y"],
                 encode(bank / row["path"] / f["file"])]
                for f in row["frames"]
            ])
        (folder / f"{key}.js").write_text(
            f"sprites({json.dumps(name)},{key},{json.dumps(frames)})"
        )
    faces = {}
    if portraits:
        for index, key in (("index", "Dialogue"), ("hud", "HUD")):
            mapping = json.loads((portraits / f"{index}.json").read_text())
            faces[key] = [encode(portraits / f) for f in mapping.get(name, [])]
    (folder / "model.js").write_text(f'receive({json.dumps(name)},"{encode(model)}",{json.dumps(faces)})')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("data", "models", "dependencies", "output"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--portraits", type=Path, help="PNG folder with index.json and hud.json")
    args = parser.parse_args()
    models = sorted(args.models.glob("*.glb"))
    if not models:
        parser.error("no GLBs found")
    dest = args.output.resolve()
    deps = args.dependencies.resolve() / "node_modules"
    dest.mkdir(parents=True, exist_ok=True)
    subprocess.run([
        deps / ".bin/esbuild", TEMPLATE / "app.js", "--bundle", "--minify",
        f"--outfile={dest / 'app.js'}",
    ], check=True, env={**os.environ, "NODE_PATH": str(deps)})
    shutil.copyfile(deps / "three/LICENSE", dest / "three-license.txt")
    options = []
    for model in models:
        pack(model, args.data, dest, args.portraits)
        name = html.escape(model.stem)
        label = re.sub(r"([a-z])([A-Z])", r"\1 \2", name)
        options.append(
            f'<option value="{name}" data-path="{model.stem.encode().hex()}">{label}</option>'
        )
    template = (TEMPLATE / "index.html").read_text()
    (dest / "index.html").write_text(template.replace("<!--actors-->", "".join(options)))


if __name__ == "__main__":
    main()
