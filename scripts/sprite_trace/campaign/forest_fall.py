"""Fit forest Robin's upright and crouching falls and common resting pose.

The first part of the crouching fall has its own support, reach and timing.
The last three original poses agree in all views. Evaluate the shared
landing once, including the motion between those poses and the weapons.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.spatial.transform import Rotation

import forest_combat as combat
import forest_stage
from forest_draw import pack
from forest_guard import GUARD
from forest_pack import attach
from forest_stance import register
from guard_restore_playback import read_tracks
from halberd import prop_scale
from john_gait import JOINTS, SIDES, rotations
from skin import skin_frames, skin_rows
from sprite_origin import NAME as ORIGIN
from stock_playback import world_matrices

UPRIGHT = "DyingUpright"
CROUCHED = "DyingCrouched"
REST = "BeingDead"
ACTIONS = {
    UPRIGHT: (
        41,
        [
            [2, 0, 0],
            [1, 6, 0],
            [3, 6, 0],
            [2, 6, 0],
            [1, 6, 0],
            [1, 6, 0],
            [2, 6, 0],
            [1, 0, 0],
        ],
    ),
    CROUCHED: (43, [[1, 0, 0], [1, 0, 0], [2, 3, 0], [1, 6, 0], [2, 6, 0], [1, 0, 0]]),
    REST: (47, [[1, 0, 0]]),
}
LEGS = tuple(
    side + part for side in SIDES for part in ("UpLeg", "Leg", "Foot", "ToeBase")
)
BONES = ("Hips", *JOINTS, *LEGS)
# The staff tilts from the forward axis, with no free spin about the shaft.
FORWARD = Rotation.from_euler("x", 90, degrees=True).as_quat()
JOIN = 14
PREFIX = 7
END = 19


def check_clock(name, extra, definitions=ACTIONS, *, loop=False):
    number, frames = definitions[name]
    if (extra["actionId"], extra["actionDone"], extra["loop"], extra["frames"]) != (
        number,
        len(frames) - 1,
        loop,
        frames,
    ):
        raise ValueError(f"Unexpected fall clock, travel or cue for {name}")


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def rows(data, n, *, external_staff=False):
    """Translations in pixels, local joint and staff rotations in degrees.

    A stowed bow uses center, rotation vector in radians and string contact
    in spine coordinates. A carried bow needs only a roll in degrees around
    its grip. The final two columns control the fingers independently of
    the physical wrist angles.
    """
    if set(data["joints"]) != set(BONES):
        raise ValueError("Missing or unknown fall joint")
    if external_staff and "staff" in data:
        raise ValueError("The staff path already comes from another constraint")
    if ("bow" in data) == ("roll" in data):
        raise ValueError("Expected exactly one bow constraint")

    def channel(key, width):
        return combat.checked(data[key], (n, width))

    return np.column_stack(
        (
            channel("travel", 2),
            channel("hips", 3),
            # Both free flight and a fixed grip use the grounded world frame.
            np.zeros((n, 6)) if external_staff else channel("staff", 6),
            *(combat.checked(data["joints"][name], (n, 3)) for name in BONES),
            channel("bow", 9) if "bow" in data else channel("roll", 1),
            channel("curl", 2),
        )
    )


def curve(data, end, landing=None, *, external_staff=False, steps=2):
    """Interpolate the measured poses with a matching velocity at the join."""
    times = np.arange(end * steps + 1) / steps
    if landing is None:
        y = rows(data, len(times), external_staff=external_staff)
        finish = np.zeros(y.shape[1])
    else:
        if steps != 2:
            raise ValueError("The crouching prefix uses half-tick controls")
        # Let the leading knee fold before swinging the thigh back.
        # Only the in-between controls move. The next sprite is at tick 2.
        times[1:4] = [0.63, 1.12, 1.56]
        prefix = rows(data, len(times) - 1, external_staff=external_staff)
        y = np.vstack([prefix, landing(JOIN)])
        finish = landing(JOIN, 1)
    # The standing fall starts in motion. In the crouch both supports
    # carry weight until the leading boot comes off the floor.
    start = (y[1] - y[0]) * steps if landing is None else np.zeros(y.shape[1])
    start[-2:] = 0
    return CubicSpline(times, y, bc_type=((1, start), (1, finish)), extrapolate=False)


def pose(actor, first, px, v, *, bow_grip=None, setup=None, ticks=None):
    travel, hips, staff, angles, bow, curl = np.split(
        v, [2, 5, 11, 11 + 3 * len(BONES), v.shape[1] - 2], axis=1
    )
    if np.any((curl < 0) | (curl > 1)):
        raise ValueError("Finger controls outside the open to closed range")
    joints = dict(zip(BONES, angles.reshape(len(v), -1, 3).swapaxes(0, 1), strict=True))
    ref = {**first, ("Staff", "rotation"): FORWARD[None]}
    tr = combat.upper(actor, ref, px, np.zeros_like(hips), hips, staff, joints)
    del tr[ORIGIN, "translation"]
    for name in LEGS:
        tr[name, "rotation"] = rotations(actor, name, joints[name])
    for side, amount in zip(SIDES, curl.T, strict=True):
        combat.free_hand(actor, tr, px, side, amount)
    if setup is not None:
        setup(tr, ticks)
    if bow_grip is not None:
        if bow.shape[1] != 1 or not np.allclose(curl[:, 0], 1):
            raise ValueError("A held bow requires a closed left hand and one roll")
        return tr, travel, bow_grip(actor, tr, px, bow[:, 0])
    if bow.shape[1] != 9:
        raise ValueError("Expected the stowed bow and its contact point")
    w = world_matrices(actor, tr)
    attach(tr, w[:, actor.names["Spine"]], px, first["Bow", "scale"][0], bow)
    return tr, travel, w


def floor(actor, world, px, skin):
    return np.fromiter(
        (p[:, 1].min() for p in skin_frames(actor, world, px, skin)),
        dtype=float,
        count=len(world),
    )


def midpoints(left, right):
    """The shortest quaternion arc has a normalized midpoint at half time."""
    mid = {}
    for key, a in left.items():
        b = right[key]
        if key[1] == "rotation":
            d = a + np.where((a * b).sum(1, keepdims=True) < 0, -b, b)
            mid[key] = d / np.linalg.norm(d, axis=1, keepdims=True)
        else:
            mid[key] = (a + b) * 0.5
    return mid


def sample(
    actor,
    first,
    px,
    skin,
    curve_fn,
    end,
    *,
    bow_grip=None,
    setup=None,
    extra_ticks=(),
    altitude=None,
    support=floor,
):
    """Resolve support changes between boots, knees, hands and torso.

    A ground contact may switch in the middle of a GLB interval. Subdivide
    locally until linear playback also follows the skinned support surface.
    During a jump the sprite origin can travel above the grounded solution.
    Use the higher position, including when a hand or foot lands early.
    """

    def evaluate(ticks):
        tr, travel, w = pose(
            actor,
            first,
            px,
            curve_fn(ticks),
            bow_grip=bow_grip,
            setup=setup,
            ticks=ticks,
        )
        base = support(actor, w, px, skin)
        if altitude is not None:
            base = np.minimum(base, -altitude(ticks))
        register(tr, base, px, travel=travel)
        return tr

    return grounded(
        actor, px, skin, end, evaluate, extra_ticks, support=support, altitude=altitude
    )


def grounded(
    actor,
    px,
    skin,
    end,
    evaluate,
    extra_ticks,
    *,
    support=floor,
    altitude=None,
    contact_error=None,
):
    """Refine GLB intervals when support or a prop contact drifts in pixel space."""
    t = np.union1d(np.arange(12 * end + 1) / 12, extra_ticks)
    if t[0] != 0 or t[-1] != end:
        raise ValueError("Sample outside the action")
    tracks = evaluate(t)
    check = np.arange(len(t) - 1)
    for _ in range(8):
        left = {k: v[check] for k, v in tracks.items()}
        right = {k: v[check + 1] for k, v in tracks.items()}
        mid = midpoints(left, right)
        # A change in the supporting foot can peak off center.
        error = np.zeros(len(check))
        for u, sample_at in (
            (0.5, mid),
            (0.25, midpoints(left, mid)),
            (0.75, midpoints(mid, right)),
        ):
            world = world_matrices(actor, sample_at)
            gap = support(actor, world, px, skin)
            if altitude is not None:
                tick = (1 - u) * t[check] + u * t[check + 1]
                height = sample_at[ORIGIN, "translation"][:, 1] * px
                gap = np.minimum(gap, height - altitude(tick))
            error = np.maximum(error, abs(gap))
            if contact_error is not None:
                error = np.maximum(error, contact_error(sample_at, px))
        split = check[error > 0.0016]
        if not len(split):
            return t, tracks
        ticks = (t[split] + t[split + 1]) * 0.5
        extra = evaluate(ticks)
        combined = np.r_[t, ticks]
        order = np.argsort(combined)
        t = combined[order]
        tracks = {k: np.concatenate((v, extra[k]))[order] for k, v in tracks.items()}
        inserted = np.searchsorted(t, ticks)
        check = np.union1d(inserted - 1, inserted)
    raise ValueError("Unable to resolve ground contacts")


def joined(actor, first, px, skin, upright, crouched, join):
    """Reuse the complete landing, even at sub-frame support changes."""
    end = int(upright.x[-1])
    prefix = int(crouched.x[-1])
    t, tr = sample(actor, first, px, skin, upright, end)
    p, pre = sample(actor, first, px, skin, crouched, prefix)
    cut = np.flatnonzero(t == join).item()
    times = np.r_[p[:-1], t[cut:] - join + prefix]
    shared = {k: np.concatenate((pre[k][:-1], v[cut:])) for k, v in tr.items()}
    resting = {k: v[-1:] for k, v in tr.items()}
    return (t, tr), (times, shared), (np.zeros(1), resting)


def motions(actor, first, px, data):
    skin = skin_rows(actor, np.arange(len(actor.v)))
    upright = curve(data[UPRIGHT], END)
    crouched = curve(data[CROUCHED], PREFIX, upright)
    pair = joined(actor, first, px, skin, upright, crouched, JOIN)
    return dict(zip((UPRIGHT, CROUCHED, REST), pair, strict=True))


def append_falls(
    src, bank, dst, definitions, generate, data, *, references=(), hold=True
):
    """Append a grounded motion with a held or animated final interval."""
    actor, doc, clips, actions = forest_stage.prepare(
        src, bank, dst, tuple(definitions)
    )
    for name in definitions:
        check_clock(name, actions[name][0], definitions)
    _, first, _ = read_tracks(actor, clips[GUARD])
    if (ORIGIN, "translation") not in first or ("LeftCurl1", "rotation") not in first:
        raise ValueError("Expected the fitted, articulated staff guard")
    refs = [read_tracks(actor, clips[key])[1] for key in references]
    paths = generate(actor, first, prop_scale(actor, "RobinHood"), data, *refs)
    if list(paths) != list(definitions):
        raise ValueError("Unexpected fall action list")
    binary = bytearray(actor.data)
    for name, (ticks, tracks) in paths.items():
        end = actions[name][1][-1]
        if hold:
            times = np.r_[ticks / 25, end]
            closed = {k: np.concatenate((v, v[-1:])) for k, v in tracks.items()}
        else:
            times = ticks / 25
            if np.float32(times[-1]) != end:
                raise ValueError(f"{name} must move through the closing timestamp")
            closed = tracks
        forest_stage.append(doc, binary, name, actions[name], times, closed)
    pack(doc, binary, dst)


def build(src, bank, dst):
    append_falls(src, bank, dst, ACTIONS, motions, controls())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("bank", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
