"""Adapt the restored Guard A/B hands to their traced polearm animations.

Run from output/cast with the repository on PYTHONPATH, after restore_body
and without --original-skin. Use the same bank name in both directories.
The fitted shaft, frame times and body tracks outside the arms stay intact.
Then run guard_restore_playback with --gestures to guide releases and
catches and to separate free hands from the pole.
"""

import argparse
from pathlib import Path

import numpy as np
from carryfit import subset
from guard_restore_hand import rig
from guard_restore_ik import align
from guard_restore_stop import UPRIGHT, donors, stop
from halberd import prop_scale
from repair_cast import append_track, save, validate
from scipy.spatial.transform import Rotation
from stock_playback import world_matrices

# Keep the support hand on the shaft until the release visible in the sprite
# views, even when the proximity test lost contact. Entries give the slide
# along the shaft in native pixels and the weight on the traced upper arm.
SUPPORT_GRIPS = {
    ("Guard A", "LookingRightAlerted", "Left"): (0.0, 128),
    ("Guard B", "WalkingSword", "Left"): (0.0, 512),
    ("Guard B", "WalkingBackwardsSword", "Left"): (0.0, 512),
    ("Guard B", "BeingWeakSword", "Left"): (-4.0, 12),
    ("Guard B", UPRIGHT, "Right"): (0.0, 128),
}


def fit_clip(actor, doc, data, bank, px, rigs, clip, arms):
    tracks = {
        (
            actor.nodes[channel["target"]["node"]].name,
            channel["target"]["path"],
        ): actor.get(clip["samplers"][channel["sampler"]]["output"])
        for channel in clip["channels"]
    }
    overrides, stations = stop(actor, bank, clip, tracks, arms)
    world = world_matrices(actor, tracks)
    n = len(world) - 1

    def write(node, kind, values):
        checked = validate(values, kind, n, clip["extras"]["loop"])
        append_track(doc, data, clip, (node, kind), checked)

    for side, hand in rigs.items():
        # Both traced guard rigs drive the first knuckle through 67 degrees.
        # Retain the curve for drawing, dropping and switching props.
        curl = tracks.get((side + "Curl1", "rotation"))
        support = SUPPORT_GRIPS.get((bank, clip["name"], side))
        if side in overrides:
            amount = overrides[side]
        elif support:
            amount = np.ones(n + 1)
        elif curl is None:
            continue
        else:
            amount = Rotation.from_quat(curl).magnitude() / np.radians(67)
        if amount.max() > 1.001:
            raise ValueError("Unexpected grip curve")
        amount = amount.clip(0, 1)
        changes = align(
            actor,
            tracks,
            world,
            px,
            bank,
            side,
            hand,
            clip,
            amount,
            support=support,
            station=stations.get(side),
        )
        for (name, kind), values in changes.items():
            write(actor.names[name], kind, values)
        marker = actor.names[side + "Grasp"]
        initial = np.asarray(actor.nodes[marker].translation)
        write(
            marker, "translation", initial + (hand.marker - initial) * amount[:, None]
        )
        for node, bend in hand.bends:
            write(
                node, "rotation", Rotation.from_rotvec(amount[:, None] * bend).as_quat()
            )


def build(path, output):
    if path.resolve() == output.resolve():
        raise ValueError("Use a separate output file")
    bank = path.stem.removesuffix("00")
    if bank not in ("Guard A", "Guard B"):
        raise ValueError(f"Unknown guard bank {path.stem}")
    actor, doc = subset(path, ())
    px = prop_scale(actor, bank + "00")
    data = bytearray(actor.data)
    rigs = rig(actor, doc, data, bank, px)
    arms = donors(actor, doc, bank)
    for clip in doc["animations"]:
        try:
            fit_clip(actor, doc, data, bank, px, rigs, clip, arms)
        except ValueError as exc:
            raise ValueError(f"{bank} {clip['name']}: {exc}") from exc
    save(output, doc, data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("output", type=Path)
    build(**vars(parser.parse_args()))
