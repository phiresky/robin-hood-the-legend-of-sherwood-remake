"""Revisit paired character reactions and noble sword strokes after the mesh bake."""

import argparse
import json
import os
import shutil
from pathlib import Path

from repair_cast import refit
from review_cast import review


def finish(bank, prior, root):
    run_pass(bank, prior, root, "paired", reactions)


def reactions(bank, actions):
    only = actions.intersection({"BeingStrangled", "Placeholder155"})
    if bank in ("Guisbourne", "sherif", "Sherif", "Longchamp"):
        only.update(
            name for name in actions if name.startswith(("Striking", "Executing"))
        )

    def hook(bank, clip, actor, tracks, original):
        if clip.name in ("BeingStrangled", "Placeholder155"):
            from strangle_fit import repair
        else:
            from lunge_fit import repair
        repair(bank, clip.name, actor, tracks)

    return only, hook, ()


def run_pass(bank, prior, root, prefix, select, *, prepare=None, screen=None):
    if prior.resolve() == root.resolve():
        raise ValueError("Use a fresh output directory")
    models = prior / "models"
    folder = f"Cast {bank}.rhs.d"
    base = prior / "patch" / folder
    rendered = root / "patch" / folder
    for name in ("before", "candidate", "base", "patch"):
        (root / name).mkdir(exist_ok=True, parents=True)
    for name in ("base", "patch"):
        dest = root / name / folder
        dest.mkdir(exist_ok=True)
        shutil.copyfile(base / "manifest.json", dest / "manifest.json")
    shutil.copyfile(
        prior / "after" / (bank + ".csv"), root / "before" / (bank + ".csv")
    )
    filename = bank + ".glb"
    actions = {
        row["action"]
        for row in json.loads((base / "manifest.json").read_bytes())["profiles"][0][
            "rows"
        ]
    }
    only, hook, references = select(bank, actions)
    candidate = root / "candidate" / filename
    if only and prepare is not None:
        prepared = root / "prepared"
        prepared.mkdir(exist_ok=True)
        prepare(bank, models / filename, prepared / filename)
        models = prepared
    if only:
        refit(
            models / filename,
            candidate,
            only,
            hook,
            isolated=True,
            references=references,
        )
    else:
        candidate.with_suffix(".json").write_text("{}")
    overrides = screen(candidate) if only and screen else None
    review(bank, models, root, force=overrides, prefix=prefix)
    images = rendered / "frames"
    images.mkdir(exist_ok=True)
    manifest = json.loads((rendered / "manifest.json").read_bytes())
    inherit_frames(base / "frames", images, manifest)


def inherit_frames(previous, images, manifest):
    """Reuse every prior patch image still referenced, regardless of pass name."""
    for name in {
        f["file"] for row in manifest["profiles"][0]["rows"] for f in row["frames"]
    }:
        if Path(name).name != name or name in ("", ".", ".."):
            raise ValueError(f"Expected a frame filename, got {name!r}")
        source = previous / name
        if not (images / name).exists() and source.is_file():
            os.link(source, images / name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("banks", nargs="+")
    parser.add_argument("--prior", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    for bank in args.banks:
        finish(bank, args.prior, args.root)
