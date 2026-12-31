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
from tempfile import TemporaryDirectory

from campaign.batches import sprite_heights
from coverage import animations

TEMPLATE = Path(__file__).parent / "viewer"


def encode(path):
    return base64.b64encode(path.read_bytes()).decode("ascii")


def pack(model, data, output, portraits):
    name = model.stem
    folder = output / "assets" / name.encode().hex()
    folder.mkdir(parents=True, exist_ok=True)
    bank = data / "Characters" / (name + ".rhs.d")
    (profile,) = json.loads((bank / "manifest.json").read_text())["profiles"]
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
            if row["action_id"] != key or len(row["frames"]) != len(
                clip["extras"]["frames"]
            ):
                raise ValueError(
                    f"{model}: mismatched action or frame count for {action}"
                )
            frames.append(
                [
                    [
                        f["offset_x"] - profile["center_x"],
                        f["offset_y"] - profile["center_y"],
                        encode(bank / row["path"] / f["file"]),
                    ]
                    for f in row["frames"]
                ]
            )
        (folder / f"{key}.js").write_text(
            f"sprites({json.dumps(name)},{key},{json.dumps(frames)})"
        )
    faces = {}
    if portraits:
        for index, key in (("index", "Dialogue"), ("hud", "HUD")):
            mapping = json.loads((portraits / f"{index}.json").read_text())
            faces[key] = [encode(portraits / f) for f in mapping.get(name, [])]
    (folder / "model.js").write_text(
        f'receive({json.dumps(name)},"{encode(model)}",{json.dumps(faces)})'
    )


def bundle(deps, entry="app.js"):
    with TemporaryDirectory() as temp:
        wasm = Path(temp) / "sprite.wasm"
        subprocess.run(
            [
                "rustc",
                "--edition=2024",
                "--target=wasm32-unknown-unknown",
                "--crate-type=cdylib",
                "-O",
                "-C",
                "strip=symbols",
                TEMPLATE / "sprite.rs",
                "-o",
                wasm,
            ],
            check=True,
        )
        script = subprocess.check_output(
            [
                deps / ".bin/esbuild",
                TEMPLATE / entry,
                "--bundle",
                "--minify",
                "--legal-comments=none",
            ],
            env={**os.environ, "NODE_PATH": str(deps)},
            text=True,
        )
        return (
            "const SPRITE_WASM="
            + json.dumps(encode(wasm))
            + ", HEIGHTS="
            + json.dumps(sprite_heights)
            + ";\n"
            + script
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path, nargs="?")
    parser.add_argument("models", type=Path, nargs="?")
    parser.add_argument("dependencies", type=Path)
    parser.add_argument("output", type=Path, nargs="?")
    parser.add_argument(
        "--portraits", type=Path, help="PNG folder with index.json and hud.json"
    )
    parser.add_argument(
        "--refresh", action="store_true", help="Reuse existing viewer assets"
    )
    parser.add_argument(
        "--standalone", type=Path, help="Also write a self-contained GLB viewer"
    )
    args = parser.parse_args()
    if not (args.output and args.models and args.data):
        if not args.standalone or args.data or args.models or args.output:
            parser.error(
                "Provide data, models, dependencies and output, or just dependencies with --standalone"
            )
    deps = args.dependencies.resolve() / "node_modules"
    script = bundle(deps)
    if args.standalone:
        template = (TEMPLATE / "index.html").read_text()
        license_text = (deps / "three/LICENSE").read_text()
        inline = script.replace("</script", r"<\/script")
        args.standalone.parent.mkdir(parents=True, exist_ok=True)
        args.standalone.write_text(
            template.replace(
                '<script src="app.js"></script>',
                f"<!-- {license_text} -->\n<script>{inline}</script>",
            )
        )
    if not args.output:
        return
    models = sorted(args.models.glob("*.glb"))
    if not models:
        parser.error("no GLBs found")
    dest = args.output.resolve()
    dest.mkdir(parents=True, exist_ok=True)
    options = []
    for model in models:
        if args.refresh:
            if not (dest / "assets" / model.stem.encode().hex() / "model.js").is_file():
                parser.error(f"Missing packaged model for {model.stem}")
        else:
            pack(model, args.data, dest, args.portraits)
        name = html.escape(model.stem)
        label = re.sub(r"([a-z])([A-Z])", r"\1 \2", name)
        options.append(
            f'<option value="{name}" data-path="{model.stem.encode().hex()}">{label}</option>'
        )
    (dest / "app.js").write_text(script)
    shutil.copyfile(deps / "three/LICENSE", dest / "three-license.txt")
    template = (TEMPLATE / "index.html").read_text()
    (dest / "index.html").write_text(
        template.replace("<!--actors-->", "".join(options))
    )


if __name__ == "__main__":
    main()
