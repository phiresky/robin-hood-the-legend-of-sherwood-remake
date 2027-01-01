"""Fit the Archer's three aim directions, four changes of aim and three shots."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicHermiteSpline, CubicSpline, PchipInterpolator
from scipy.spatial.transform import Rotation
from scripts.third_person.actors import variant_names

import archer_forward as forward
import archer_stave as stave
import forest_stage
from archer_contacts import LEAN, SHOT, UP
from archer_stance import contact
from forest_draw import pack
from forest_fall import floor, grounded
from forest_transfer import smooth
from greatsword_falls import fit_grip, replace
from halberd import prop_scale
from halberd_hands import frame
from leg_posture import orientation, unit
from skin import skin_rows
from stock_playback import world_matrices

AIM = "AimingWithBow"
HIGH = "Up"
LOW = "LeaningOut"
LOWER = "TransitionLoweringBow"
RAISE = "TransitionRaisingBowLeaningOut"
CHANGE = [[0, 0, 0], [1, 0, 0], [0, 0, 0]]
FIRE = [[0, 0, 178], [0, 0, 0], [1, 0, 0], [0, 0, 0]]
HELD = [[0, 0, 0]]
ACTIONS = {
    AIM: (89, HELD),
    UP: (90, CHANGE),
    LOWER: (91, CHANGE),
    AIM + HIGH: (92, HELD),
    SHOT: (93, FIRE),
    SHOT + HIGH: (94, FIRE),
    LEAN: (234, CHANGE),
    RAISE: (235, CHANGE),
    AIM + LOW: (236, HELD),
    SHOT + LOW: (237, FIRE),
}
ROUTES = {UP: (LOWER, HIGH), LEAN: (RAISE, LOW)}
STATION = -0.076
# Offsets in sprite pixels. FINGER is in the right hand's own grip frame.
# The Archer hooks the lower cord with three fingers below the arrow.
FINGER = np.array([-0.064, -0.187, 2.50])
REST = np.array([-0.79, -2.026, 0.0])
TILT = 0.181
ARROW = np.array([1.0, 0.815 / 1.841, 1.0])
CLOSED = 0.869
OPEN = 0.165


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def check_clock(name, extra):
    number, drawings = ACTIONS[name]
    done = 1 if name.startswith(SHOT) else len(drawings) - 1
    if (
        extra["actionId"] != number
        or extra["actionDone"] != done
        or extra["frames"] != drawings
        or extra["loop"]
    ):
        raise ValueError(f"Unexpected Archer timing, travel or cue for {name}")


def rows(name, record):
    shooting = name.startswith(SHOT)
    times = np.array([0, 1, 2, 4]) if shooting else np.arange(7) / 2
    body, fingers = forward.rows(record, len(times))
    if not np.all(fingers[:, 0] == 1) or fingers[0, 1] != CLOSED:
        raise ValueError("Both Archer grips must start closed")
    if shooting:
        if fingers[1, 1] != OPEN:
            raise ValueError("The Archer must let go on the shot cue")
    elif not np.all(fingers[:, 1] == CLOSED):
        raise ValueError("Keep hold of the string while changing aim")
    return times, body, fingers


def recoil(t):
    # Hold the aim for the beginning of the loose, then follow through.
    return np.where(
        t <= 1,
        PchipInterpolator(
            [0, 0.345, 0.531, 0.74, 1, 2, 4], [0, 0.025, 0.136, 0.504, 1, 2, 4]
        )(t),
        t,
    )


def release(t):
    """Let the string slip between the opening thumb and fingertips."""
    offset = PchipInterpolator(
        [0, 0.095, 0.158, 0.23, 0.316, 0.428, 0.534, 0.67],
        [
            FINGER,
            [-0.072, -0.263, 2.71],
            [-0.120, -0.346, 2.99],
            [-0.203, -0.527, 3.126],
            [-0.20, -0.919, 3.16],
            [0.443, -1.192, 3.16],
            [1.37, -1.446, 3.081],
            [1.56, -1.599, 2.96],
        ],
    )(np.minimum(0.67, t))
    return offset, 1 - smooth(t, 0.493, 0.996)


def thumb(first, tracks, amount):
    for name in ("RightCurlThumb1", "RightCurlThumb2"):
        key = name, "rotation"
        axis = Rotation.from_quat(first[key][:1]).as_rotvec()
        tracks[key] = Rotation.from_rotvec(amount[:, None] * axis).as_quat()


def support(actor, first, px, skin, body, fingers, opening=None):
    """Seat the grip on the palm before placing the boots and loose gear."""
    tracks = forward.body_tracks(actor, first, px, body, fingers)
    if opening is not None:
        thumb(first, tracks, opening)
    w = world_matrices(actor, tracks)
    point, axis = contact(body[:, -14:-7], STATION, "Left", px)
    fit_grip(actor, tracks, w, px, "Left", point, axis, np.ones(len(w)))
    forward.place(tracks, px, body[:, :2], floor(actor, w, px, skin))
    return tracks, world_matrices(actor, tracks)


def finger(actor, w, px):
    """Position of the arrow nock in metres, reconstructed from the draw hand."""
    h = actor.names["RightHand"]
    base = np.linalg.solve(orientation(actor.transforms()[h]), frame("Right"))
    claw = w[:, actor.names["RightGrasp"], :3, 3]
    return claw + orientation(w[:, h]) @ (base @ FINGER / px)


def shaft(tr, pos, direction, normal, visible):
    y = unit(direction)
    x = unit(np.cross(y, normal))
    basis = np.stack((x, y, np.cross(x, y)), axis=-1)
    tr["Arrow", "translation"] = pos
    tr["Arrow", "rotation"] = Rotation.from_matrix(basis).as_quat()
    tr["Arrow", "scale"] = np.asarray(visible)[:, None] * ARROW


def draw(tr, length, px, visible, *, seat=1.0):
    """Return contact points and axes for the fingers, in the moving bow frame."""
    nock = stave.draw(tr, length, seat=seat)
    basis = Rotation.from_quat(tr["Bow", "rotation"]).as_matrix()
    target = tr["Bow", "translation"] + basis @ (REST / px)
    shaft(tr, nock, target - nock, basis[:, :, 1], visible)
    # The upper string node follows the positive pole, now below the palm.
    rail = unit(nock - tr["Upper string", "translation"])
    return nock * px, unit(rail + TILT * basis[:, :, 2])


def sequence(actor, first, px, skin, name, record):
    times, body, fingers = rows(name, record)
    curves = CubicSpline(times, body, bc_type=("natural", "clamped"), extrapolate=False)
    curl = PchipInterpolator(times, fingers, extrapolate=False)
    shooting = name.startswith(SHOT)

    def evaluate(ticks):
        # Subdivision requests can omit the first key. Keep the release
        # hand anchored to the original aiming point as the bow recoils.
        extra = int(shooting and ticks[0] != 0)
        t = np.r_[0.0, ticks] if extra else ticks
        phase = recoil(t) if shooting else t
        grip = curl(phase)
        opening = None
        if shooting:
            grip[:, 1] = np.where(
                t < 1, CLOSED + (OPEN - CLOSED) * smooth(t, 0, 0.31), grip[:, 1]
            )
            opening = PchipInterpolator(
                [0, 0.12, 0.24, 0.315, 0.45, 0.65, 1, 2, 4],
                np.r_[CLOSED, 0.732, 0.578, 0.451, 0.306, 0.16, fingers[1:, 1]],
            )(t)
        tr, w = support(actor, first, px, skin, curves(phase), grip, opening)
        normal = orientation(w[:, actor.names["Bow"]])[:, :, 2]
        length = ((tr["Bow", "translation"] - finger(actor, w, px)) * normal).sum(1)
        if shooting:
            # Release from rest, accelerating through the braced position.
            u = np.clip((t - 0.31) / 0.69, 0, 1)
            length = stave.REST + (length[0] - stave.REST) * np.cos(u * np.pi / 2)
        point, axis = draw(tr, length, px, (t < 1) if shooting else np.ones(len(t)))
        if shooting:
            offset, amount = release(t)
            point, axis = (
                np.broadcast_to(point[0], point.shape),
                np.broadcast_to(axis[0], axis.shape),
            )
        else:
            offset, amount = FINGER, np.ones(len(t))
        fit_grip(actor, tr, w, px, "Right", point, axis, amount, contact=offset)
        return {key: values[extra:] for key, values in tr.items()}

    # The string moves most quickly between the aiming pose and the cue.
    # Split the first tick more finely so it stays seated even between keys.
    end = int(times[-1])
    dense = np.arange(24 * end + 1) / 24
    if shooting:
        dense = np.union1d(dense, np.arange(97) / 96)
    return grounded(
        actor, px, skin, end, evaluate, dense, contact_error=stave.contact_error
    )


def share(target, k, source, j):
    """Copy one complete pose, including the nock and all limb rotations."""
    if target.keys() != source.keys():
        raise ValueError("Mismatched Archer channels at join")
    for key, values in target.items():
        p = source[key][j]
        if np.array_equal(values[k], p):
            continue
        if key[1] == "rotation" and np.dot(values[k], p) < 0:
            p = -p
        if not np.allclose(values[k], p, atol=3e-5, rtol=0):
            raise ValueError(f"Archer poses disagree at {key}")
        values[k] = p


def motions(actor, first, px, records):
    if set(records) != {UP, LEAN, SHOT, SHOT + HIGH, SHOT + LOW}:
        raise ValueError("Expected two changes of aim and three releases")
    skin = skin_rows(actor, np.arange(len(actor.v)))
    paths = {}
    for name, (other, suffix) in ROUTES.items():
        ticks, tracks = sequence(actor, first, px, skin, name, records[name])
        if AIM not in paths:
            paths[AIM] = np.zeros(1), {k: a[:1] for k, a in tracks.items()}
        else:
            share(tracks, 0, paths[AIM][1], 0)
        paths[name] = ticks, tracks
        # The returning action reaches the middle drawing after one tick
        # even though its first interval travels further along the path.
        reverse = CubicHermiteSpline([0, 1, 3], [3, 1, 0], [-2.35, -0.84, -0.38])(
            ticks
        )[::-1]
        reverse[[0, -1]] = 0, 3
        paths[other] = reverse, {k: a[::-1] for k, a in tracks.items()}
        paths[AIM + suffix] = np.zeros(1), {k: a[-1:] for k, a in tracks.items()}
    for suffix in ("", HIGH, LOW):
        name = SHOT + suffix
        ticks, tracks = sequence(actor, first, px, skin, name, records[name])
        share(tracks, 0, paths[AIM + suffix][1], 0)
        if suffix == LOW:
            share(tracks, -1, paths[SHOT][1], -1)
        paths[name] = (ticks, tracks)
    return paths


def step_visibility(doc, names):
    """Pass the intact arrow to the game projectile on the release cue."""
    index = next(i for i, n in enumerate(doc["nodes"]) if n.get("name") == "Arrow")
    for clip in doc["animations"]:
        if clip["name"] in names:
            (entry,) = [
                c
                for c in clip["channels"]
                if c["target"] == {"node": index, "path": "scale"}
            ]
            clip["samplers"][entry["sampler"]]["interpolation"] = "STEP"


def build(src, dst):
    actor, doc, clips, sources = forest_stage.prepare(src, src, dst, tuple(ACTIONS))
    if len(actor.v) != 33762 or variant_names(doc, "Archer") != [
        f"Archer{i:02}" for i in range(6)
    ]:
        raise ValueError("Expected the restored six-uniform Archer")
    for name in ACTIONS:
        check_clock(name, sources[name][0])
    first = forward.template(actor, clips)
    paths = motions(actor, first, prop_scale(actor, "Archer00"), controls())
    binary = bytearray(actor.data)
    stave.attach(actor, doc, binary)
    replace(doc, binary, sources, paths, {})
    step_visibility(doc, {name for name in ACTIONS if name.startswith(SHOT)})
    pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
