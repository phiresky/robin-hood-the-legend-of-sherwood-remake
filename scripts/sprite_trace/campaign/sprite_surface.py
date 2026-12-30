"""Store the floor under a sprite as animated empty nodes.

Ordinary GLB viewers ignore the markers. In the sprite rasterizer the floor
can disappear, or end at a ledge parallel to the actor's local X axis. One
set of values describes all camera directions. Both markers are children
of SpriteOrigin, so each landing is specified in the same space as the
game's anchor.
"""

import numpy as np

from repair_cast import append_track
from sprite_clock import game_keys

FLOOR = "SpriteFloor"
LEDGE = "SpriteLedge"


def channels(extras, times, grounded, edges):
    """Expand native floor states to the common clock without interpolation."""
    ids = game_keys(extras, times)
    count = len(ids) - 1
    if len(grounded) != count or len(edges) != count:
        raise ValueError("A floor state is required for every sprite frame")
    frames = np.searchsorted(ids, np.arange(len(times)), side="right") - 1
    frames[-1] = 0 if extras["loop"] else count - 1
    present = np.asarray(grounded)
    if present.dtype != bool or present.shape != (count,):
        raise ValueError("The floor visibility must be a boolean per frame")
    ledge = np.array([edge is not None for edge in edges])
    if (ledge & ~present).any():
        raise ValueError("Cannot place a ledge without a floor")

    def scale(mask):
        return np.repeat(mask[frames, None], 3, axis=1).astype("<f4")

    tracks = {}
    if not present.all():
        tracks[FLOOR, "scale"] = scale(present)
    if ledge.any():
        points = np.zeros((count, 3), "<f4")
        for i in np.flatnonzero(ledge):
            if np.shape(edges[i]) != (2,) or not np.isfinite(edges[i]).all():
                raise ValueError("A ledge needs a finite height and depth")
            points[i, 1:] = edges[i]
        tracks[LEDGE, "scale"] = scale(ledge)
        tracks[LEDGE, "translation"] = points[frames]
    return tracks


class Surfaces:
    """Lazily add one floor marker and one optional ledge to the scene."""

    def __init__(self):
        self.markers = {}

    def add(self, doc, binary, origin, clip, times, grounded, edges):
        tracks = channels(clip["extras"], times, grounded, edges)
        for (name, path), values in tracks.items():
            if name not in self.markers:
                nodes = doc["nodes"]
                parent = nodes[origin]
                if parent.get("extras", {}).get("spriteOrigin") is not True:
                    raise ValueError("Expected the sprite projection origin")
                flag = {FLOOR: "spriteFloor", LEDGE: "spriteLedge"}[name]
                if any(
                    n.get("name") == name or n.get("extras", {}).get(flag)
                    for n in nodes
                ):
                    raise ValueError(f"{name} already present")
                self.markers[name] = len(nodes)
                parent.setdefault("children", []).append(len(nodes))
                node = {"name": name, "extras": {flag: True}}
                if name == LEDGE:
                    node["scale"] = [0, 0, 0]
                nodes.append(node)
            target = (self.markers[name], path)
            append_track(doc, binary, clip, target, values)
            clip["samplers"][-1]["interpolation"] = "STEP"
