"""Confirm the ready pose, both ways out, and their contact with the boost."""

import os
import unittest
from pathlib import Path

import numpy as np

import shoulder_ready as ready
from carrier_contacts import common_clock, evaluate
from carryfit import subset
from guard_restore_playback import read_tracks
from halberd import prop_scale
from hand_intersections import HandClearance
from leg_posture import orientation
from mesh_contacts import intersects
from shoulder_climb import BOOST, LOWER
from shoulder_support import HOLD
from skin import skin_frames
from sling_clearance import prop
from sprite_clock import game_keys
from stock_playback import world_matrices

TICKS = {
    ready.STAND: [0, 7, 10, 13, 29, 34, 39, 46, 49, 52, 68, 73, 78],
    ready.ENTER: [0, 1, 3, 6, 8],
    ready.READY: [0, 2],
    ready.LEAVE: [0, 1, 4, 6, 8],
    ready.RELEASE: [0, 2, 5, 7, 8],
}


class Timing(unittest.TestCase):
    def test_return_is_the_same_movement_on_its_own_clock(self):
        track = {("Hips", "translation"): np.arange(3 * ready.STEPS + 1)}
        for name in (ready.ENTER, ready.LEAVE, ready.RELEASE):
            clock = np.array(TICKS[name], dtype=float) / 25
            times, tracks = ready.motion(None, track, track, name, clock)
            self.assertTrue(np.all(np.diff(times) > 0))
            np.testing.assert_array_equal(
                times[[0, ready.STEPS, 2 * ready.STEPS, -2, -1]], clock
            )
            motion = next(iter(tracks.values()))
            np.testing.assert_array_equal(motion[-1], motion[-2])
            direction = -1 if name == ready.LEAVE else 1
            np.testing.assert_array_equal(
                motion[:-1], next(iter(track.values()))[::direction]
            )

    def test_complete_controls(self):
        for (node, kind), values in ready.controls().items():
            self.assertEqual(values.shape, (4, 4 if kind == "rotation" else 3), node)
            if kind == "rotation":
                np.testing.assert_allclose(np.linalg.norm(values, axis=1), 1, atol=1e-6)
        with self.assertRaises(ValueError):
            ready.motion(None, {}, {}, ready.STAND, [0, 1])


@unittest.skipUnless(
    os.getenv("SHOULDER_READY"), "set SHOULDER_READY to the fitted LittleJohn.glb"
)
class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        actor, doc = subset(Path(os.environ["SHOULDER_READY"]), ())
        cls.actor = actor
        cls.px = prop_scale(actor, "LittleJohn")
        clips = {c["name"]: c for c in doc["animations"]}
        cls.source = {}
        cls.world = {}
        for name in (*ready.ACTIONS, BOOST, LOWER, HOLD):
            clock, tracks, modes = read_tracks(actor, clips[name])
            keys = game_keys(clips[name]["extras"], clock)
            if name in TICKS:
                np.testing.assert_array_equal(
                    clock[keys], np.array(TICKS[name], dtype="<f4") / 25
                )
            cls.source[name] = clock, tracks, modes
            cls.world[name] = world_matrices(
                actor, {key: v[keys] for key, v in tracks.items()}
            )

    def test_joins(self):
        w = self.world
        for name in ready.ACTIONS:
            self.assertIn(ready.ANCHOR, self.source[name][1])
        np.testing.assert_array_equal(w[ready.STAND][:7], w[ready.STAND][6:])
        np.testing.assert_array_equal(w[ready.ENTER][:-1], w[ready.LEAVE][-2::-1])
        for pose in [w[ready.ENTER][0], w[ready.LEAVE][-1], w[ready.RELEASE][-1]]:
            np.testing.assert_array_equal(pose, w[ready.STAND][0])
        for pose in [
            w[ready.ENTER][-1],
            *w[ready.READY],
            w[ready.LEAVE][0],
            w[LOWER][-1],
        ]:
            np.testing.assert_array_equal(pose, w[BOOST][0])
        np.testing.assert_array_equal(w[ready.RELEASE][0], w[HOLD][0])
        np.testing.assert_array_equal(w[ready.RELEASE][1], w[BOOST][4])

    def test_boot_plant_and_clearance(self):
        check_stance(
            self,
            self.actor,
            self.px,
            self.world[BOOST][0],
            self.source,
            (ready.STAND, ready.ENTER, ready.RELEASE),
        )


def check_stance(case, actor, px, stance, source, names):
    """Check all exported keys and midpoints of a stationary action."""
    hands = [HandClearance(actor, s, forearm=True) for s in ("Left", "Right")]
    for name in names:
        clock = source[name][0]
        world = evaluate(actor, source[name], common_clock(name, clock, clock))
        for side in ("Left", "Right"):
            foot = actor.names[side + "Foot"]
            drift = world[:, foot] - stance[foot]
            case.assertLess(np.max(abs(drift)) * px, 0.02)
        for k, body in enumerate(skin_frames(actor, world, px)):
            with case.subTest(clip=name, sample=k):
                m = world[k]
                case.assertLess(abs(body[:, 1].min()), 0.012)
                for hand in hands:
                    case.assertIsNone(hand.first(body, m))
                shaft, faces = prop(actor, m, "Staff", px)
                case.assertFalse(
                    intersects(
                        shaft,
                        faces,
                        orientation(m[actor.names["Staff"]]),
                        body,
                        actor.faces,
                    )
                )


if __name__ == "__main__":
    unittest.main()
