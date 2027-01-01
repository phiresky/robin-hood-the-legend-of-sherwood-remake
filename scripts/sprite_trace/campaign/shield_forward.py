"""Fit Soldier A's two forward falls and the corresponding resting poses.

The two falls agree in all sixteen views after the opening drawing.
Only the armed opening shows a blade. The release and landing of the
loose sword are a physical interpretation for continuous playback.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicHermiteSpline, CubicSpline
from scipy.spatial.transform import Rotation

import forest_stage
import shield_falls as falls
from forest_draw import pack
from forest_fall import check_clock, grounded
from greatsword_rise import articulate
from halberd import prop_scale
from skin import skin_rows

UPRIGHT = "DyingUpright"
DRAWN = "DyingSword"
REST = "BeingDead"
ARMED = "BeingDeadSword"
FALL = [
    [2, 0, 0],
    [1, 6, 0],
    [3, 6, 0],
    [2, 6, 0],
    [1, 6, 0],
    [1, 6, 0],
    [2, 6, 0],
    [1, 0, 0],
]
ACTIONS = {
    UPRIGHT: (41, FALL),
    REST: (47, falls.STILL),
    DRAWN: (105, FALL),
    ARMED: (106, falls.STILL),
}
# Ticks at 25 Hz. The sword settles before the body rolls over the forearm.
RELEASE = 3.0
IMPACT = 11.0
SETTLED = 13.5
END = 19
BALANCE = 5.42  # Native pixels along the blade from the hilt origin.


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def curves(data):
    """Reuse the half-tick body and shield samples from 9.5 ticks onward."""
    if set(data) != {UPRIGHT, DRAWN, "drop"}:
        raise ValueError("Expected the two forward falls and one loose sword path")
    upright = falls.rows(data[UPRIGHT], 39, False)
    first = falls.rows(data[DRAWN], 19, False)
    drawn = np.concatenate((first, upright[len(first) :]))
    for q in (drawn[:, -11:-7], drawn[:, -4:]):
        if q[18] @ q[19] <= 0:
            raise ValueError("Broken prop rotation at the common landing")
    return {
        name: CubicSpline(
            np.arange(len(values)) / 2,
            values,
            bc_type=("natural", "clamped"),
            extrapolate=False,
        )
        for name, values in ((UPRIGHT, upright), (DRAWN, drawn))
    }


def fingers(t):
    """Open the fingers first so the hilt can pass the thumb."""

    def closed(start, end):
        u = np.clip((t - start) / (end - start), 0.0, 1.0)
        return 1.0 - u * u * (3.0 - 2.0 * u)

    return np.column_stack((closed(0, 2.86), closed(3.71, 5.61), closed(3.58, 5.25)))


def sword(t, record, px):
    """Move about the balance point in world space, independently of sprite travel."""
    poses = np.asarray(record, dtype=float)
    if (
        poses.shape != (3, 7)
        or not np.isfinite(poses).all()
        or not np.allclose(np.linalg.norm(poses[:, 3:], axis=1), 1.0, rtol=0, atol=2e-6)
    ):
        raise ValueError(
            "Expected a hilt point and unit quaternion at start, release and rest"
        )
    rotations = Rotation.from_quat(poses[:, 3:])
    start, release, rest = poses[:, :3] + BALANCE * rotations.as_matrix()[:, :, 1]
    gravity = np.array([0.0, -9.81 * px / 25**2, 0.0])
    slide = np.array([-0.83, 0.0, 0.52])
    duration = IMPACT - RELEASE
    velocity = (rest - slide - release) / duration - 0.5 * gravity * duration
    # Match the outbound velocity to the arc at the instant of release.
    held = CubicHermiteSpline(
        [0.0, RELEASE], [start, release], [(release - start) / RELEASE, velocity]
    )
    turn = (rotations[1] * rotations[0].inv()).as_rotvec()
    spin = (rotations[2] * rotations[1].inv()).as_rotvec() / duration
    swing = CubicHermiteSpline(
        [0.0, RELEASE], [np.zeros(3), turn], [turn / RELEASE, spin]
    )
    grip_time = np.minimum(t, RELEASE)
    flight = np.clip(t - RELEASE, 0.0, duration)[:, None]
    rotation = (
        Rotation.from_rotvec(flight * spin)
        * Rotation.from_rotvec(swing(grip_time))
        * rotations[0]
    )
    center = held(grip_time) + flight * (velocity + 0.5 * gravity * flight)
    # A short rebound and less than one pixel of horizontal skid.
    u = np.clip((t - IMPACT) / (SETTLED - IMPACT), 0.0, 1.0)
    center += (u * (2.0 - u))[:, None] * slide
    center[:, 1] += 4.0 * 0.36 * u * (1.0 - u)
    return (center - BALANCE * rotation.as_matrix()[:, :, 1]) / px, rotation.as_quat()


def motions(actor, first, px, data):
    skin = skin_rows(actor, np.arange(len(actor.v)))
    belt = falls.side_belt(actor, px)
    body = curves(data)
    paths = {}
    for name, hold in ((UPRIGHT, REST), (DRAWN, ARMED)):

        def evaluate(ticks, name=name):
            # The right fingers are open by the time the hand takes any
            # weight, so they cannot affect the floor fit during release.
            tr = falls.pose(actor, first, px, skin, belt, body[name](ticks), False)
            if name == DRAWN:
                for key, values in first.items():
                    if key[0].startswith("RightCurl"):
                        tr[key] = np.repeat(values[:1], len(ticks), axis=0)
                articulate(tr, fingers(ticks), side="Right")
                tr["Sword", "translation"], tr["Sword", "rotation"] = sword(
                    ticks, data["drop"], px
                )
            return tr

        ticks, tracks = grounded(actor, px, skin, END, evaluate, ())
        for key in tracks:
            if key[1] == "rotation":
                tracks[key] = forest_stage.samples(tracks[key], key[1], len(ticks))
        paths[name] = ticks, tracks
        paths[hold] = np.zeros(1), {key: v[-1:] for key, v in tracks.items()}
    return paths


def build(src, dst):
    actor, doc, clips, sources = forest_stage.prepare(src, src, dst, tuple(ACTIONS))
    for name in ACTIONS:
        check_clock(name, sources[name][0], ACTIONS)
    paths = motions(
        actor,
        falls.template(actor, clips),
        prop_scale(actor, "Soldier A00"),
        controls(),
    )
    binary = bytearray(actor.data)
    falls.replace(doc, binary, sources, paths, {})
    pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
