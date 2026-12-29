"""Measure non-hand mesh vertices inside Little John's shaft at common sample times."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from carryfit import subset
from cast_export import game_keys
from guard_restore_ik import norm, unit
from halberd import prop_scale
from john_restore_playback import read
from stock_playback import world_matrices


def sample_native(times, tr, inter, ids, steps):
    # A common clock keeps adding extra corrective keys from changing the metric.
    native = times[ids].astype(float)
    clock = (
        native[:-1, None] + np.diff(native)[:, None] * np.arange(steps) / steps
    ).ravel()
    i = np.searchsorted(times, clock, side="right") - 1
    t = ((clock - times[i]) / (times[i + 1] - times[i]))[:, None]
    sampled = {}
    for k, v in tr.items():
        if inter[k] == "STEP":
            sampled[k] = v[i]
        elif inter[k] != "LINEAR":
            raise ValueError(inter[k])
        elif k[1] == "rotation":
            src = Rotation.from_quat(v[i])
            angle = (src.inv() * Rotation.from_quat(v[i + 1])).as_rotvec()
            sampled[k] = (src * Rotation.from_rotvec(t * angle)).as_quat()
        else:
            sampled[k] = v[i] + t * (v[i + 1] - v[i])
    return sampled


class ShaftAudit:
    def __init__(self, a):
        self.px = prop_scale(a, "LittleJohn")
        self.index = a.names["Staff"]
        mesh = a.a.meshes[a.nodes[self.index].mesh]
        shape = a.get(mesh.primitives[0].attributes.POSITION) * self.px
        self.length = abs(shape[:, 1]).max()
        self.radius = norm(shape[:, [0, 2]]).max()
        names = np.array([a.nodes[i].name for i in a.ids])[
            a.j[np.arange(len(a.v)), a.w.argmax(1)]
        ]
        use = np.flatnonzero([not ("Hand" in i or "Curl" in i) for i in names])
        joints, slots = np.unique(a.j[use], return_inverse=True)
        self.nodes = np.asarray(a.ids)[joints]
        self.inv = a.inv[joints]
        x = np.zeros((len(use), len(joints), 4), dtype="f")
        np.add.at(
            x,
            (np.arange(len(use))[:, None], slots),
            a.coords[use, None] * a.w[use, :, None],
        )
        self.x = x.reshape(len(use), -1)

    def penetration(self, w):
        shaft = w[:, self.index]
        size = norm(shaft[:, :3, 1])[:, 0]
        trans = (w[:, self.nodes] @ self.inv)[:, :, :3]
        trans[:, :, :, 3] -= shaft[:, None, :3, 3]
        rot = unit(shaft[:, :3, :3].transpose(0, 2, 1))
        transform = (rot[:, None] @ trans).transpose(0, 2, 1, 3)
        scores = []
        for chunk in np.array_split(transform, 1 + len(w) // 18):
            local = chunk.reshape(len(chunk) * 3, -1).astype("f") @ self.x.T * self.px
            x, y, z = local.reshape(len(chunk), 3, -1).transpose(1, 0, 2)
            inside = x * x + z * z < self.radius**2
            scores.append((inside & (np.abs(y) < self.length)).sum(1))
        return np.concatenate(scores) * (size > 0.01)


def audit(path, steps):
    a, d = subset(path, ())
    surface = ShaftAudit(a)
    for clip in d["animations"]:
        t, tr, inter = read(a, clip)
        ids = game_keys(clip["extras"], t)
        w = world_matrices(a, sample_native(t, tr, inter, ids, steps))
        counts = surface.penetration(w)
        print(
            clip["name"],
            len(w),
            int((counts > 0).sum()),
            int(counts.sum()),
            int(counts.max()),
            flush=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--steps", type=int, default=5)
    audit(**vars(parser.parse_args()))
