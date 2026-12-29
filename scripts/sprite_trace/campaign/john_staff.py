"""Reseat Little John's staff on the restored, finished animation bank."""

import argparse
from pathlib import Path

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.spatial.transform import Rotation

from carryfit import subset
from cast_export import game_keys
from guard_restore_ik import norm, unit
from guard_restore_playback import write_tracks
from halberd import prop_scale
from john_restore import layout
from john_restore_playback import read
from john_staff_motion import correct, refine
from repair_cast import append_track, save, validate
from stock_playback import world_matrices


class Surface:
    """Pose weighted body vertices in staff coordinates, avoiding a distance grid."""

    def __init__(self, a):
        self.index = a.names["Staff"]
        names = np.array([a.nodes[i].name for i in a.ids])[
            a.j[np.arange(len(a.v)), a.w.argmax(1)]
        ]
        use = np.flatnonzero(
            [
                i.startswith(
                    (
                        "Spine",
                        "LeftShoulder",
                        "RightShoulder",
                        "Hips",
                        "RightUpLeg",
                        "LeftUpLeg",
                        "Head",
                        "neck",
                    )
                )
                for i in names
            ]
        )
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

    def local(self, w, px):
        shaft = w[:, self.index]
        trans = (w[:, self.nodes] @ self.inv)[:, :, :3]
        trans[:, :, :, 3] -= shaft[:, None, :3, 3]
        rot = unit(shaft[:, :3, :3].transpose(0, 2, 1))
        transform = (rot[:, None] @ trans).transpose(0, 2, 1, 3)
        return (transform.reshape(len(w) * 3, -1).astype("f") @ self.x.T * px).reshape(
            len(w), 3, -1
        )


def clearance(points, bias=0.0):
    """Minimum translation of a cylinder tangent to the cloak at a small pitch."""
    x, y, z = points
    mask = (np.abs(x) < 1.12) & (np.abs(y) < 41.76)
    if not mask.any():
        raise ValueError("No body under stowed staff")
    # Account for the shaft radius and the spacing between sampled vertices.
    margin = np.sqrt(np.maximum(0, 1.12**2 - x[mask] ** 2))
    t = np.linspace(-0.32, 0.32, 65)
    below = margin - z[mask]
    offset = (below + t[:, None] * y[mask]).max(1).clip(min=0)
    # The largest visual discrepancies occur at the ends extending
    # beyond the silhouette. Keep one tip over its original trace.
    k = (offset**2 + 8**2 * t**2 + (bias * offset - 33 * t) ** 2).argmin()
    return offset[k], t[k]


def mount(surface, w, tr, px, loop, name):
    shaft = w[:, surface.index]
    valid = norm(shaft[:, :3, 1])[:, 0] > 0.01
    if not valid.any():
        return
    bounds = np.zeros((len(w), 2))
    for k, points in zip(
        np.flatnonzero(valid), surface.local(w[valid], px), strict=True
    ):
        bias = 0.0
        if (
            name in ("WalkingUpright", "RunningUpright", "WalkingStairs", "Turning")
            or "WaitingUpright" in name
        ):
            bias = 1.0
        elif "Crouched" in name:
            bias = -1.0
        bounds[k] = clearance(points, bias)
    bounds[:, 0] = np.minimum(bounds[:, 0], 9.0)
    # Blend support-plane changes between poses. The repeated seam must
    # get the same adjustment as the first key.
    if loop:
        smooth = gaussian_filter1d(bounds[:-1], 0.9, axis=0, mode="wrap")
        smooth = np.vstack([smooth, smooth[0]])
    else:
        smooth = gaussian_filter1d(bounds, 0.85, axis=0, mode="nearest")
    adjust = 0.55 * bounds + 0.45 * smooth
    adjust[~valid] = 0
    q = Rotation.from_quat(tr["Staff", "rotation"])
    pos = tr["Staff", "translation"] - q.as_matrix()[:, :, 2] * adjust[:, :1] / px
    q = q * Rotation.from_euler("x", np.arctan(adjust[:, 1:2]))
    if "Crouch" in name and "Climbing" not in name:
        # A long pole reaches below the feet when bending over. Slide it
        # along its own axis so that the contact plane is unchanged.
        direction = q.as_matrix()[:, :, 1]
        height = pos[:, 1] * px
        lift = np.maximum(
            0.0,
            41.76 * np.abs(direction[:, 1]) * norm(shaft[:, :3, 1])[:, 0]
            + 0.9
            - height,
        )
        travel = np.minimum(lift / np.maximum(np.abs(direction[:, 1]), 0.5), 6.0)
        pos += direction * (travel * np.sign(direction[:, 1]) * valid / px)[:, None]
    return {("Staff", "rotation"): q.as_quat(), ("Staff", "translation"): pos}


def build(path, output):
    if path.resolve() == output.resolve() or path.stem != "LittleJohn":
        raise ValueError("Use a separate output for LittleJohn")
    a, d = subset(path, ())
    px = prop_scale(a, "LittleJohn")
    data = bytearray(a.data)
    surface = Surface(a)
    for c in d["animations"]:
        name = c["name"]
        t, tr, inter = read(a, c)
        w = world_matrices(a, tr)
        if name in (
            "UsingLever",
            "ExtractingArrowSword",
            "StrikingRoundLeftSword",
            "StrikingSemiroundLeftSword",
            "ExecutingSword",
            "StrikingLeftSmalltalk",
            "StrikingSemiroundRightSword",
            "ParryingLowLeftSmalltalk",
            "StrikingLeftSword",
            "StrikingStraightStrongSword",
            "TransitionRaisingSword",
            "TransitionLoweringSword",
        ):
            active = np.array(
                [
                    Rotation.from_quat(tr[side + "Curl1", "rotation"]).magnitude()
                    > 0.999 * layout(side).pivots[0][2]
                    if (side + "Curl1", "rotation") in tr
                    else np.zeros(len(t), bool)
                    for side in ("Right", "Left")
                ]
            ).T

            ids = game_keys(c["extras"], t)
            changes = correct(a, w, tr, px, active, t, ids)
            for v in changes.values():
                v[-1] = v[ids[0 if c["extras"]["loop"] else -2]]
            fitted = tr | {k: v.astype("<f4") for k, v in changes.items()}
            refined, tracks = refine(a, px, t, fitted, inter)
            write_tracks(a, d, data, c, t, tr, refined, tracks)
            continue
        elif (
            ("RightCurl1", "rotation") in tr
            or "Sword" in name
            or name in ("BeingUnconscious", "DyingCrouched", "WakingUp")
            or name.startswith(("BeingLifted", "BeingDropped", "BeingCarried"))
        ):
            continue
        else:
            changes = mount(surface, w, tr, px, c["extras"]["loop"], name)
        if changes:
            for (bone, kind), v in changes.items():
                append_track(
                    d,
                    data,
                    c,
                    (a.names[bone], kind),
                    validate(v, kind, len(t) - 1, c["extras"]["loop"]),
                )
    save(output, d, data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("output", type=Path)
    build(**vars(parser.parse_args()))
