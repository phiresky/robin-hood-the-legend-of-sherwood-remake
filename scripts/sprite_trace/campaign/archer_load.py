"""Take an arrow from the Archer's quiver, nock it and draw the bow.

The forward and reverse actions have different clocks. Follow one motion
between the shared poses, including the reach above the helmet and the
passage between the feathers at the mouth of the case.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator
from scripts.third_person.actors import variant_names

import archer_forward as forward
import archer_shoot as aim
import archer_stave as stave
import forest_stage
from archer_contacts import LOAD, UNLOAD
from forest_draw import pack
from forest_fall import grounded
from forest_transfer import smooth
from greatsword_falls import fit_grip, replace
from halberd import prop_scale
from halberd_hands import frame
from leg_posture import orientation, unit
from skin import skin_rows

ACTIONS = {LOAD: (87, [0, 2, 1, 1, 2, 1, 0]), UNLOAD: (88, [0, 1, 2, 1, 0])}
GRAB = 0.967
SEATED = 9.35
END = 13


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def check_clock(name, extra):
    number, delays = ACTIONS[name]
    if (
        extra["actionId"] != number
        or extra["actionDone"] != len(delays) - 1
        or extra["frames"] != [[delay, 0, 0] for delay in delays]
        or extra["loop"]
    ):
        raise ValueError(f"Unexpected timing, cue or travel in {name}")


def clock(t, reverse=False):
    """Keep the original drawings fixed and ease the fast turns of the wrist."""
    phase = [0, 1, 4, 4.65, 5.13, 6, 8, 8.53, 8.78, 9.16, 9.84, 11, 13]
    if reverse:
        # Unloading omits the two partial draws. The whole approach to
        # the string must fit inside the first interval on the way back.
        ticks = [8, 6, 3, 2.52, 1.81, 1, 0.66, 0.572, 0.485, 0.38, 0.285, 0.197, 0]
    else:
        ticks = [0, 1, 4, 4.38, 5.02, 6, 8, 8.48, 8.98, 9.61, 10.06, 11, 13]
    result = PchipInterpolator(phase, ticks, extrapolate=False)(t)
    return np.where(t == END, ticks[-1], result)


def mix(u, a, b):
    return a + (b - a) * u[:, None]


def point(axes, offset):
    return np.einsum("nik,nk->ni", axes, offset)


def vectors(data, key, count):
    v = np.asarray(data[key], dtype=float)
    if v.shape != (count, 3) or not np.isfinite(v).all():
        raise ValueError(f"Expected {count} finite {key} controls")
    return v


def curves(data, px, draw):
    t = np.asarray(data["times"], dtype=float)
    if (
        t[0] != 0
        or t[-1] != END
        or not np.all(np.diff(t) > 0)
        or not np.isin([0, 1, 4, 6, 8, 11, END], t).all()
    ):
        raise ValueError("Incomplete load controls")
    body, fingers = forward.rows(data["pose"], len(t))
    grasp = vectors(data, "grasp", len(t))
    if (
        not np.all(fingers[:, 0] == 1)
        or fingers[0, 1] != 0.397
        or fingers[-1, 1] != aim.CLOSED
        or not np.array_equal(grasp[-1], aim.FINGER)
    ):
        raise ValueError("Broken grip at an Archer action boundary")
    transition = t[(t >= 8) & (t <= 11)]
    pull = np.asarray(data["pull"], dtype=float)
    if pull.shape != (5,) or not np.all(
        np.diff(np.r_[stave.REST * px, pull, draw]) > 0
    ):
        raise ValueError("The Archer must draw continuously to the aiming point")
    return (
        CubicSpline(t, body, bc_type=("natural", "clamped"), extrapolate=False),
        PchipInterpolator(t, fingers),
        PchipInterpolator(t, grasp),
        *(
            PchipInterpolator(transition, vectors(data, key, len(transition)))
            for key in ("pole", "nock", "shelf")
        ),
        PchipInterpolator(
            [0, 9.84, 10, 10.29, 10.64, 11, 12, 13],
            np.r_[stave.REST, stave.REST, pull / px, draw / px],
        ),
    )


def pickup(t, quiver, base, palm_axis, slide):
    """The arrow stays centered until the point clears the rolled rim."""
    origin, vertical = quiver
    height = ((base - origin) * vertical).sum(1)
    # A full-length shaft in this case rests just above the inner floor.
    nock_height = np.maximum(18.985, height + slide)
    clear = smooth(t, 4.817, 5.03)
    direction = unit(mix(clear, -vertical, palm_axis))
    grip = mix(clear, origin + vertical * height[:, None], base)
    nock = grip - direction * (nock_height - height)[:, None]
    target = nock + direction * ((base - nock) * direction).sum(1)[:, None]
    return nock, direction, target


def movement(actor, first, px, skin, data):
    last, curl = forward.rows(data["pose"], len(data["times"]))
    _, w = aim.support(actor, first, px, skin, last[-1:], curl[-1:])
    bow = w[0, actor.names["Bow"]]
    draw = (bow[:3, 3] - aim.finger(actor, w, px)[0]) @ orientation(bow)[:, 2] * px
    body, fingers, grasp, pole, approach, shelf, length = curves(data, px, draw)
    hand = actor.names["RightHand"]
    bind = np.linalg.solve(orientation(actor.transforms()[hand]), frame("Right"))

    def evaluate(t):
        tracks, world = aim.support(actor, first, px, skin, body(t), fingers(t))
        bow = world[:, actor.names["Bow"]]
        case = world[:, actor.names["Quiver"]]
        center = bow[:, :3, 3] * px
        axes = orientation(bow)
        palm = orientation(world[:, hand]) @ bind
        grip = world[:, actor.names["RightGrasp"], :3, 3] * px
        offset = grasp(t)
        along = offset[:, 2].copy()
        carry = t < 6
        offset[carry, 2] = 0
        base = grip + point(palm, offset)
        quiver = case[:, :3, 3] * px, orientation(case)[:, :, 1]
        lifted, direction, target = pickup(t, quiver, base, palm[:, :, 2], -along)

        # Slide the nock from the little finger to the thumb. Bring the
        # shaft beside the riser before closing the fingers on the cord.
        s = np.clip(t, 8, 11)
        pin = stave.draw(tracks, length(t), seat=smooth(t, 2, 5)) * px
        hook = np.where((t < SEATED)[:, None], center + point(axes, approach(s)), pin)
        rest = unit(center + point(axes, shelf(s)) - hook)
        slide = smooth(t, 8.26, 8.78)
        nock = mix(slide, base, hook)
        shaft = unit(mix(smooth(t, 8.58, 8.935), palm[:, :, 2], rest))
        nock[carry] = lifted[carry]
        shaft[carry] = direction[carry]

        # A fixed lateral reference is well separated from the shaft
        # during the overhead turn. Roll onto the bow frame once horizontal.
        side = unit(np.cross(shaft, axes[:, :, 1]))
        normal = np.cross(
            mix(smooth(t, 8.854, 10.96), np.array([1.0, 0.0, 0.0]), side), shaft
        )
        aim.shaft(tracks, nock / px, shaft, normal, t >= GRAB)

        cord = unit(pin - tracks["Upper string", "translation"] * px)
        seated = unit(cord + aim.TILT * axes[:, :, 2])
        axis = unit(mix(smooth(t, 8.6, 9.07), unit(pole(s)), seated))
        hook[carry] = target[carry]
        axis[carry] = direction[carry]
        amount = smooth(t, 0.775, 0.961) * (1.0 - smooth(t, 4.52, 5.035))
        fit_grip(
            actor,
            tracks,
            world,
            px,
            "Right",
            hook,
            axis,
            slide + amount,
            contact=offset,
        )
        return tracks

    return evaluate


def motions(actor, first, px, data):
    skin = skin_rows(actor, np.arange(len(actor.v)))
    evaluate = movement(actor, first, px, skin, data)
    ticks = np.union1d(
        np.arange(32 * END + 1) / 32,
        np.r_[GRAB, SEATED, np.arange(460, 514) / 100, np.arange(836, 985) / 100],
    )
    time, tracks = grounded(
        actor, px, skin, END, evaluate, ticks, contact_error=stave.contact_error
    )
    reverse = {key: v[::-1] for key, v in tracks.items()}
    return {LOAD: (clock(time), tracks), UNLOAD: (clock(time, True)[::-1], reverse)}


def build(src, dst):
    actor, doc, clips, sources = forest_stage.prepare(src, src, dst, tuple(ACTIONS))
    if stave.WOOD not in actor.names or variant_names(doc, "Archer") != [
        f"Archer{i:02}" for i in range(6)
    ]:
        raise ValueError("Expected the Archer with an articulated bow and six uniforms")
    for name in ACTIONS:
        check_clock(name, sources[name][0])
    first = forward.template(actor, clips)
    paths = motions(actor, first, prop_scale(actor, "Archer00"), controls())
    binary = bytearray(actor.data)
    replace(doc, binary, sources, paths, {})
    aim.step_visibility(doc, ACTIONS)
    pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
