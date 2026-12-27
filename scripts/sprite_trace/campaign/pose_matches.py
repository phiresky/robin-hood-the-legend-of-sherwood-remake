"""Propose lower-error poses only where every original heading and anchor repeats."""

import argparse
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

from batches import height, reference_height
from carryfit import subset
from contour_bake import metrics
from fidelity import embedded_frames
from pixel_pose import MARKERS, _world
from repair_cast import refit, tracks_for


def signature(directions, k):
    # Compare complete PNG payloads, including transparency and cast shadows.
    return tuple(tuple(direction[k]) for direction in directions)


def visible_tracks(tracks, k, hidden):
    # Preserve the hidden key's transform for interpolation into its own clip.
    absent = {
        node
        for node in hidden
        if (node, "scale") not in tracks or not tracks[node, "scale"][k].any()
    }
    return frozenset(key for key in tracks if key[0] not in absent)


def nearby(channels, a, i, b, j, delta):
    """Bound movement in native space as well as local joint twist."""
    if np.max(np.linalg.norm(delta, axis=1)) > 2.5:
        return False
    threshold = np.cos(np.deg2rad(36) / 2)
    return all(
        abs(a[key][i] @ b[key][j]) >= threshold
        for key in channels
        if key[1] == "rotation"
    )


def propose(src, out, assets, *, local=False):
    bank = src.stem
    actor, _ = subset(src, ("",))
    hidden = {
        node.name
        for node in actor.nodes
        if node.scale is not None and not np.any(node.scale)
    }
    tracks = {}
    markers = {}
    groups = defaultdict(list)
    keys = set()
    with np.load(src.parent / "scores.npz") as scores:
        for clip in actor.a.animations:
            name = clip.name
            if name not in scores:
                continue
            tr = tracks_for(actor, clip)
            tracks[name] = tr
            directions = embedded_frames(assets, bank, clip.extras["actionId"])
            rows = scores[name][1]
            if (
                len(rows) != len(clip.extras["frames"])
                or len(directions) != 16
                or any(len(d) != len(rows) for d in directions)
            ):
                raise ValueError(f"{bank}/{name}: inconsistent sample counts")
            if local:
                world = _world(actor, tr, len(rows))
                markers[name] = world[:, [actor.names[j] for j in MARKERS]][
                    :, :, :3, 3
                ] * (
                    height(bank)
                    / reference_height(actor.a.asset.extras, np.ptp(actor.v[:, 1]))
                )
            for k, row in enumerate(rows):
                key = signature(directions, k)
                keys.add(key)
                current = metrics(row)
                groups[key, visible_tracks(tr, k, hidden)].append(
                    (current["loss"], name, k, current["iou"])
                )
        if set(tracks) != set(scores):
            raise ValueError("Scores include unknown clips")
    changes = defaultdict(dict)
    for (_, channels), group in groups.items():
        ranked = sorted(group)
        for previous, name, k, overlap in group:
            for loss, source, i, iou in ranked:
                if previous - loss < 0.002:
                    break
                if iou < overlap:
                    continue
                if local and not nearby(
                    channels,
                    tracks[source],
                    i,
                    tracks[name],
                    k,
                    markers[source][i] - markers[name][k],
                ):
                    continue
                changes[name][k] = (source, i)
                break

    def apply(bank, clip, actor, tr, original):
        for k, (source, i) in changes[clip.name].items():
            for key in visible_tracks(tr, k, hidden):
                tr[key][k] = tracks[source][key][i]

    out.mkdir(parents=True, exist_ok=True)
    refit(src, out / src.name, only=set(changes), hook=apply)
    report = {
        "unique": len(keys),
        "poses": sum(map(len, groups.values())),
        "changes": changes,
    }
    (out / "matches.json").write_text(json.dumps(report, indent=2))
    print(len(keys), "distinct sprite poses across", report["poses"], "keys")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--assets", type=Path, default=Path("CastViewer/assets"))
    p.add_argument(
        "--nearby",
        action="store_true",
        help="Require similar joint rotations and limb endpoints",
    )
    a = p.parse_args()
    propose(a.src, a.out, a.assets, local=a.nearby)
