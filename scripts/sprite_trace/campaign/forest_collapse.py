"""Fit Robin's forward fall and the matching resting pose with the bow."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.spatial.transform import Rotation, RotationSpline

import forest_draw as draw
import forest_stance as stance
import forest_transfer as transfer
from carryfit import subset
from forest_bow_reaction import DEAD, DIE, PULL, STEPS
from forest_grasp import Arm
from guard_restore_playback import read_tracks
from halberd import prop_scale
from skin import skin_frames
from sprite_clock import game_keys
from stock_playback import world_matrices

LEGS = (
    "RightUpLeg",
    "RightLeg",
    "RightFoot",
    "LeftUpLeg",
    "LeftLeg",
    "LeftFoot",
)
POSES = np.arange(8)


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def rotation(at, quaternions, t):
    return RotationSpline(at, Rotation.from_quat(quaternions))(t)


def body(tr, data, t):
    """Fold the spine over the planted knee and let the feet rise on impact."""
    tr["Hips", "translation"] = PchipInterpolator(POSES, data["pelvis"])(t)
    for name, q in data["torso"].items():
        tr[name, "rotation"] = rotation(POSES, q, t).as_quat()
    # The legs have extra controls for the step, knee contact and boot roll.
    legs = np.asarray(data["legs"])
    curves = legs[:, 1:].reshape(len(legs), len(LEGS), 4)
    for name, q in zip(LEGS, curves.swapaxes(0, 1), strict=True):
        tr[name, "rotation"] = rotation(legs[:, 0], q, t * STEPS).as_quat()
    mount = np.asarray(data["quiver"])
    tr["Quiver mount", "translation"] = PchipInterpolator(POSES, mount[:, :3])(t)
    tr["Quiver mount", "rotation"] = rotation(POSES, mount[:, 3:], t).as_quat()


def equipment(tr, data, px, samples):
    """Keep the back staff clear of the boots as the handheld bow rolls flat."""
    staff = np.asarray(data["staff"])
    center = PchipInterpolator(staff[:, 0], staff[:, 1:4])(samples)
    tr["Staff", "translation"] = center / px
    tr["Staff", "rotation"] = rotation(staff[:, 0], staff[:, 4:], samples).as_quat()

    rows = np.asarray(data["bow"])
    handle = PchipInterpolator(rows[:, 0], rows[:, 1:4])(samples)
    r = rotation(rows[:, 0], rows[:, 4:8], samples)
    scale = PchipInterpolator(rows[:, 0], rows[:, 8:])(samples)
    bow = transfer.rig_bow(tr, px, handle, r, scale, np.zeros_like(handle))
    for node in ("Top string", "Bottom string"):
        tr[node, "scale"][:, [0, 2]] *= 0.45
    return handle, bow


def hands(actor, tr, data, px, samples, handle, bow):
    world = world_matrices(actor, tr)
    grip = transfer.controls()
    left = np.asarray(data["left"])
    seed = draw.arm_pose(left[:, 0], left[:, 1:], samples)
    draw.hold_bow(Arm(actor, world, "Left", px), tr, seed, grip["Left"], handle, bow)

    # The free hand draws in to the chest and passes over the lower limb of
    # the bow. Keep the palm open as the back of the hand meets the floor.
    right = np.asarray(data["right"])
    pose = draw.arm_pose(right[:, 0], right[:, 1:], samples)
    chain = Arm(actor, world, "Right", px)
    marker = np.tile(chain.palm @ chain.frame.T, (len(samples), 1))
    bends = np.tile(grip["Right"]["angles"][0], (len(samples), 1))
    chain.write(tr, pose, marker, np.zeros_like(marker), bends)


def collapse(actor, raw, px, data):
    samples = np.arange(7 * STEPS + 1)
    t = samples / STEPS
    tr = {k: v[:-1].astype(float) for k, v in raw.items()}
    body(tr, data, t)
    handle, bow = equipment(tr, data, px, samples)
    hands(actor, tr, data, px, samples, handle, bow)
    # The support surface moves from the rear toe to the knee and finally
    # the torso. In each case level the actual skinned surface.
    positions = skin_frames(actor, world_matrices(actor, tr), px)
    base = np.array([points[:, 1].min() for points in positions])
    travel = np.asarray(data["travel"])
    path = PchipInterpolator(travel[:, 0], travel[:, 1:])(t)
    stance.register(tr, base, px, travel=path)
    return tr


def build(src, dst):
    if dst.resolve() == src.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Use a separate output for the bow fall")
    actor, doc = subset(src, (DIE, DEAD, PULL))
    clips = {c["name"]: c for c in doc["animations"]}
    origin = stance.ORIGIN, "translation"
    if origin not in read_tracks(actor, clips[PULL])[1]:
        raise ValueError("Run forest_withdraw before the bow fall")
    times, raw, _ = read_tracks(actor, clips[DIE])
    hold_times, hold, _ = read_tracks(actor, clips[DEAD])
    if origin in raw or origin in hold:
        raise ValueError("The bow fall already has a sprite origin")
    for name, keys, last in ((DIE, times, 7), (DEAD, hold_times, 0)):
        e = clips[name]["extras"]
        expected = np.r_[np.arange(last + 1) * STEPS, last * STEPS + 1]
        if (
            e["loop"]
            or e["actionDone"] != last
            or not np.array_equal(game_keys(e, keys), expected)
        ):
            raise ValueError(f"{name} timing changed")
    tr = collapse(actor, raw, prop_scale(actor, "RobinHood"), controls())
    binary = bytearray(actor.data)
    draw.write(actor, doc, binary, clips[DIE], tr, {})
    resting = {key: values[-1:] for key, values in tr.items()}
    draw.write(actor, doc, binary, clips[DEAD], resting, {})
    draw.pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
