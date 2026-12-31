"""Shorten Robin's rigid staff and keep its planted end on the ground."""

import argparse
from collections import Counter
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

import forest_relax as idle
from carryfit import subset
from forest_body import patch
from forest_grasp import Arm
from forest_provoke import TAUNT
from guard_restore_ik import arm, corrections
from guard_restore_playback import read_tracks
from halberd import prop_scale
from repair_cast import save
from stock_playback import world_matrices

# The sprite tracer measures a 70.34 pixel median across eleven staff moves.
# The visible cap edges extend a fraction beyond the centers of the end pixels.
OLD_HALF = 36.54
HALF = 35.0
PLANTED = (idle.REST, idle.LOOK, idle.DRAW, TAUNT)
POSITION = ("Staff", "translation")


def trim(vertices, px):
    """Keep the original radius, ferrules, grip bands and surface normals."""
    xyz = vertices.copy()
    y = xyz[:, 1]
    ends = np.abs(y) * px > 30
    if (
        xyz.shape != (330, 3)
        or ends.sum() != 198
        or not np.allclose(
            [y.min() * px, y.max() * px], [-OLD_HALF, OLD_HALF], atol=1e-4
        )
    ):
        raise ValueError("Expected the untrimmed forest staff")
    y[ends] -= np.sign(y[ends]) * ((OLD_HALF - HALF) / px)
    return xyz


def distance(name, count):
    """Travel along the axis only when planting the positive end."""
    index = np.arange(count)
    if name in (idle.REST, idle.LOOK):
        u = np.ones(count)
    elif name == idle.DRAW and count == 105:
        # Keep the pickup in common with the guard and stow clips.
        u = (index - 80) / 16
    elif name == TAUNT and count == 114:
        # Once the right forearm clears the cord, bring the palm down
        # with the handle. Reverse the path before returning to guard.
        u = (np.minimum(index, 112 - index) - 26) / 13
    else:
        raise ValueError(f"Unknown staff planting path for {name} with {count} keys")
    u = np.clip(u, 0, 1)
    return (OLD_HALF - HALF) * u**2 * (3 - 2 * u)


def retarget(actor, px, name, tracks):
    world = world_matrices(actor, tracks)
    shaft = world[:, actor.names["Staff"]]
    travel = distance(name, len(world))
    axis = shaft[:, :3, 1]
    if not np.allclose(np.linalg.norm(axis, axis=1), 1.0, atol=1e-6):
        raise ValueError("Staff must be a rigid unscaled prop")
    delta = travel[:, None] * axis
    result = {POSITION: (tracks[POSITION] + delta / px).astype("<f4")}
    if name != TAUNT:
        return result

    # In the taunt the hand keeps a fixed station. Use the wrist as the
    # marker and solve the three proximal joints without turning the palm.
    side = "Right"
    chain = Arm(actor, world, side, px)
    nodes, anchors, basis, _ = arm(actor, side, world, px)
    wrist = anchors[:, -1]
    active = travel > 0
    target, _ = chain.pin(
        basis, wrist + delta, -np.broadcast_to(chain.palm, wrist.shape), active
    )
    for node, change in corrections(nodes, basis, target):
        key = actor.nodes[node].name, "rotation"
        q = Rotation.from_quat(tracks[key][active])
        values = tracks[key].copy()
        values[active] = (q * Rotation.from_rotvec(change[active])).as_quat()
        result[key] = values
    return result


def build(src, dst):
    if src.resolve() == dst.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the full-length input for comparison")
    actor, doc = subset(src, ())
    px = prop_scale(actor, "RobinHood")
    node = doc["nodes"][actor.names["Staff"]]
    (part,) = doc["meshes"][node["mesh"]]["primitives"]
    attr = part["attributes"]["POSITION"]
    binary = bytearray(actor.data)
    patch(actor, doc, binary, attr, trim(actor.get(attr), px))
    clips = {c["name"]: c for c in doc["animations"]}
    uses = Counter(s["output"] for c in doc["animations"] for s in c["samplers"])
    for name in PLANTED:
        clip = clips[name]
        _, tracks, modes = read_tracks(actor, clip)
        indices = {
            (actor.nodes[ch["target"]["node"]].name, ch["target"]["path"]): clip[
                "samplers"
            ][ch["sampler"]]["output"]
            for ch in clip["channels"]
        }
        for key, values in retarget(actor, px, name, tracks).items():
            index = indices[key]
            if uses[index] != 1 or modes[key] != "LINEAR":
                raise ValueError(f"Expected independent linear keys for {name} {key}")
            patch(actor, doc, binary, index, values)
    save(dst, doc, binary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
