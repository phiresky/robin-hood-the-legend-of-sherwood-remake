"""Check the pose order, free-hand gesture and interpolated staff contacts."""

import os
import unittest
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

import john_provoke as provoke
from carryfit import subset
from guard_restore_playback import read_tracks
from halberd import prop_scale
from john_combat_checks import check_grip, check_source, check_stance
from john_gait import SIDES
from sprite_clock import game_keys
from stock_playback import sample_tracks, world_matrices


class Timing(unittest.TestCase):
    def setUp(self):
        self.native = np.array(provoke.TICKS, dtype="<f4") / 25
        self.times = provoke.clock(self.native)
        self.rows = np.searchsorted(self.times, self.native)

    def test_native_keys_and_final_hold(self):
        np.testing.assert_array_equal(self.times[self.rows], self.native)
        self.assertGreater(np.diff(self.times).min(), 0.004)
        self.assertEqual(self.rows[-2], len(self.times) - 2)
        invalid = self.native.copy()
        invalid[4] += 0.04
        with self.assertRaises(ValueError):
            provoke.clock(invalid)

    def test_staff_is_fixed_while_the_other_hand_moves(self):
        _, staff, stance, _ = provoke.controls()
        swing = provoke.swing(self.native, self.times, staff)
        np.testing.assert_allclose(
            swing[self.rows], staff[[0, 1, 2, 2, 2, 2, 2, 2, 2, 1, 0, 0]]
        )
        planted = swing[self.rows[2] : self.rows[8] + 1]
        np.testing.assert_array_equal(np.ptp(planted, axis=0), np.zeros(6))
        path = provoke.gesture(self.native, self.times, stance)
        np.testing.assert_allclose(path[self.rows], stance[provoke.POSES], atol=1e-10)
        np.testing.assert_allclose(path[-2:], stance[[0, 0]], atol=1e-10)


@unittest.skipUnless(
    os.getenv("JOHN_PROVOKE"), "Set JOHN_PROVOKE to the fitted LittleJohn.glb"
)
class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        a, doc = subset(Path(os.environ["JOHN_PROVOKE"]), (provoke.ACTION,))
        cls.actor = a
        cls.px = prop_scale(a, "LittleJohn")
        cls.clips = {c["name"]: c for c in doc["animations"]}
        clip = cls.clips[provoke.ACTION]
        t, tr, mode = read_tracks(a, clip)
        if set(mode.values()) != {"LINEAR"} or clip["extras"]["loop"]:
            raise ValueError("Expected a one-shot gesture with linear tracks")
        cls.native = game_keys(clip["extras"], t)
        cls.times = t
        cls.tracks = tr
        cls.step = 4
        dense = sample_tracks(a, a.a.animations[0], tr, cls.step)
        cls.world = world_matrices(a, dense)

    @unittest.skipUnless(
        os.getenv("JOHN_GAIT"), "Set JOHN_GAIT to check the source rig"
    )
    def test_source_geometry_events_and_other_actions(self):
        check_source(self, Path(os.environ["JOHN_GAIT"]), (provoke.ACTION,))

    def test_repeated_poses_and_palm(self):
        a = self.actor
        rows = self.native * self.step
        world = self.world[rows]
        np.testing.assert_allclose(world, world[provoke.POSES], atol=2e-6)
        start = world[:, a.names[provoke.ORIGIN], :3, 3]
        wrist = (world[:, a.names["LeftHand"], :3, 3] - start) * self.px
        self.assertLess(wrist[2, 2], 1)
        self.assertGreater(wrist[4, 2], 12)
        self.assertGreater(wrist[4, 1] - wrist[2, 1], 7)
        self.assertGreater(wrist[4, 2] - wrist[6, 2], 2.5)
        fingers = self.tracks["LeftCurl1", "rotation"][self.native]
        curl = Rotation.from_quat(fingers).magnitude()
        self.assertLess(curl[4], 0.07)
        self.assertGreater(curl[6], 0.35)
        self.assertLess(curl[4], curl[5])
        self.assertLess(curl[5], curl[6])

    def test_no_sliding_or_twisted_wrist(self):
        a = self.actor
        w = self.world
        station = check_grip(self, w, "Right")
        np.testing.assert_allclose(station, provoke.GRIP, atol=0.025)
        for side in SIDES:
            name = side + "Hand"
            rest = Rotation.from_quat(a.nodes[a.names[name]].rotation)
            q = Rotation.from_quat(self.tracks[name, "rotation"])
            self.assertLess(np.rad2deg((q * rest.inv()).magnitude()).max(), 35)
        for (name, kind), values in self.tracks.items():
            if kind == "rotation":
                q = Rotation.from_quat(values)
                self.assertLess(
                    np.rad2deg((q[1:] * q[:-1].inv()).magnitude()).max(), 8, name
                )

    def test_footing_staff_tip_and_clipping(self):
        a = self.actor
        w = self.world
        first, last = self.native[[2, 8]] * self.step
        shaft = w[:, a.names["Staff"]]
        self.assertLess(np.ptp(shaft[first : last + 1], axis=0).max(), 1e-6)
        check_stance(self, w, (first, last))


if __name__ == "__main__":
    unittest.main()
