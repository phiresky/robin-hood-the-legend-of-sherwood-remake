"""Refit the campaign's embedded GLB animation tracks without mutating the inputs."""

import argparse
import importlib
import json
import struct
from pathlib import Path

import numpy as np

from carryfit import subset


def family(bank):
    if bank.startswith("Robin"):
        return "robin"
    if bank in ("LittleJohn", "MerryManStaff", "Friar Tuck"):
        return "staff"
    if bank.startswith("Soldier "):
        return "soldiers"
    if bank.startswith(("Officer", "Officier", "Guard ")):
        return "guards"
    if bank.startswith(("Archer", "Crossbowman", "MerryManBow")):
        return "ranged"
    if bank in ("LadyMarian", "Stuteley", "WillScarlet"):
        return "heroes"
    if bank.startswith("Knight") or bank in (
        "Guisbourne",
        "Scatlock",
        "Sherif",
        "sherif",
        "Ranulph",
        "PrinceJohn",
        "Longchamp",
        "Longchamp Dead",
    ):
        return "mounted"
    if bank in ("MerryManA", "MerryManB", "MerryManC", "Allan", "Trainer", "Godwin"):
        return "merry"
    if bank.startswith(("ManCivilian", "WomanCivilian")) or bank in (
        "Priest",
        "TaxeCollector",
        "MarianneWedding",
        "Mendicant",
        "Child",
    ):
        return "civilians"
    raise ValueError(f"No campaign rig for {bank}")


def tracks_for(actor, clip):
    return {
        (actor.nodes[c.target.node].name, c.target.path): actor.get(
            clip.samplers[c.sampler].output
        )
        for c in clip.channels
    }


def validate(values, kind, n, loop):
    values = np.asarray(values, dtype="<f4").copy()
    if (
        values.shape != (n + 1, 4 if kind == "rotation" else 3)
        or not np.isfinite(values).all()
    ):
        raise ValueError(f"Invalid {kind} track of length {n}: {values.shape}")
    values[n] = values[0 if loop else n - 1]
    if kind == "rotation":
        lengths = np.linalg.norm(values, axis=1)
        if not np.allclose(lengths, 1, atol=0.001):
            raise ValueError("Invalid quaternion")
        values /= lengths[:, None]
        for frame in range(1, n + 1):
            if values[frame] @ values[frame - 1] < 0:
                values[frame] *= -1
    return values


def append_track(doc, binary, clip, target, values):
    # Accessors are shared between actions. Never overwrite another clip's data.
    node, kind = target
    channels, samplers = clip["channels"], clip["samplers"]
    channel = next(
        (c for c in channels if c["target"] == {"node": node, "path": kind}), None
    )
    if channel is None:
        channels.append(
            {"sampler": len(samplers), "target": {"node": node, "path": kind}}
        )
        sampler = {"input": samplers[0]["input"], "interpolation": "LINEAR"}
        samplers.append(sampler)
    else:
        sampler = samplers[channel["sampler"]]
    if doc["accessors"][sampler["input"]]["count"] != len(values):
        raise ValueError("Sampler length mismatch")
    sampler["output"] = len(doc["accessors"])
    doc["accessors"].append(
        {
            "bufferView": len(doc["bufferViews"]),
            "componentType": 5126,
            "count": len(values),
            "type": f"VEC{values.shape[1]}",
        }
    )
    doc["bufferViews"].append(
        {"buffer": 0, "byteOffset": len(binary), "byteLength": values.nbytes}
    )
    binary.extend(values.tobytes())


def save(path, doc, binary):
    doc["buffers"][0]["byteLength"] = len(binary)
    meta = json.dumps(doc, separators=(",", ":")).encode()
    meta += b" " * (-len(meta) % 4)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("wb") as stream:
        stream.write(
            struct.pack(
                "<4sIII4s", b"glTF", 2, 28 + len(meta) + len(binary), len(meta), b"JSON"
            )
        )
        stream.write(meta)
        stream.write(struct.pack("<I4s", len(binary), b"BIN\0"))
        stream.write(binary)
    tmp.replace(path)


def initial_fit(bank, clip, actor, tracks, original):
    action = clip.name
    if (
        family(bank) != "civilians"
        and not bank.startswith("Knight")
        and action != "WaitingHidden"
        and ("Hips", "translation") in tracks
        and not any(k[1] == "scale" and values.any() for k, values in tracks.items())
    ):
        from repair_civilians import JOINTS, fit_body

        if all((name, "rotation") in tracks for name in JOINTS):
            fit_body(bank, action, actor, tracks)
    importlib.import_module("repair_" + family(bank)).repair(
        bank, action, actor, tracks
    )


def refit(src, out, only=None, hook=initial_fit, *, isolated=False, references=()):
    if src.resolve() == out.resolve():
        raise ValueError("Use a separate output directory")
    bank = src.stem
    # Reference clips are available to the solver, but only selected actions
    # receive new tracks. Keep the serialized and decoded clip order aligned.
    prefixes = (
        tuple(only) + tuple(references) if isolated and only is not None else ("",)
    )
    actor, doc = subset(src, prefixes)
    raw_clips = (a for a in doc["animations"] if a["name"].startswith(prefixes))
    binary = bytearray(actor.data)
    changes = {}
    for clip, raw in zip(actor.a.animations, raw_clips, strict=True):
        action = clip.name
        if only is not None and action not in only:
            continue
        n = len(clip.extras["frames"])
        orig = tracks_for(actor, clip)
        tracks = {k: v.copy() for k, v in orig.items()}
        hook(bank, clip, actor, tracks, orig)
        frames = set()
        for key, values in tracks.items():
            name, kind = key
            if key in orig and np.array_equal(values, orig[key]):
                continue
            values = validate(values, kind, n, clip.extras["loop"])
            if key in orig:
                delta = np.linalg.norm(values[:n] - orig[key][:n], axis=1)
                if kind == "rotation":
                    delta = np.minimum(
                        delta, np.linalg.norm(values[:n] + orig[key][:n], axis=1)
                    )
                changed = np.flatnonzero(delta > 1e-6)
                if not len(changed):
                    continue
                frames.update(changed.tolist())
            else:
                frames.update(range(n))
            append_track(doc, binary, raw, (actor.names[name], kind), values)
        if frames:
            changes[action] = sorted(frames)
    save(out, doc, binary)
    out.with_suffix(".json").write_text(json.dumps(changes))
    print(
        bank,
        len(changes),
        "clips,",
        sum(map(len, changes.values())),
        "poses changed",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("banks", nargs="+")
    parser.add_argument("--models", type=Path, default=Path("models"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    for name in sorted(args.models.glob("*.glb")):
        if (
            "all" in args.banks
            or name.stem in args.banks
            or family(name.stem) in args.banks
        ):
            refit(name, args.out / name.name)
