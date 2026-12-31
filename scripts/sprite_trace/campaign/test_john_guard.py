"""Verify the repeated staff poses and the different timing of the recovery."""

import os
import unittest
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

import john_guard as guard
from carryfit import subset
from guard_restore_playback import read_tracks
from halberd import prop_scale
from john_combat_checks import check_grip, check_source, check_stance
from john_gait import SIDES
from sprite_clock import game_keys
from stock_playback import sample_tracks, world_matrices


class Timing(unittest.TestCase):
    def test_native_poses_and_grip_spacing(self):
        _, _, stance, _ = guard.controls()
        data = guard.curves(stance)
        route = {
            guard.WAIT: [0, 1, 2, 3, 2, 1, 0],
            guard.ENTER: [0, 4, 5, 5],
            guard.HOLD: [5, 5],
            guard.LEAVE: [4, 0, 0],
        }
        for name, ticks in guard.TICKS.items():
            native = np.array(ticks, dtype="<f4") / 25
            times, rows = guard.clock(name, native)
            self.assertEqual(len(times), len(rows))
            self.assertGreater(np.diff(times).min(), 0.002)
            i = np.searchsorted(times, native)
            np.testing.assert_array_equal(times[i], native)
            np.testing.assert_allclose(data[rows[i]], stance[route[name]], atol=1e-10)
            native[-1] += 0.04
            with self.assertRaises(ValueError):
                guard.clock(name, native)
        self.assertGreater((data[:, 6] - data[:, 5]).min(), 17)

    def test_exit_retraces_only_the_lower_half(self):
        def path(name):
            t = np.array(guard.TICKS[name], dtype="<f4") / 25
            return guard.clock(name, t)

        up, first = path(guard.ENTER)
        down, last = path(guard.LEAVE)
        np.testing.assert_array_equal(first[: guard.SWEEP + 1], last[-2::-1])
        np.testing.assert_allclose(2 * up[: guard.SWEEP + 1], down[:-1])


@unittest.skipUnless(
    os.getenv("JOHN_GUARD"), "Set JOHN_GUARD to the parrying LittleJohn.glb"
)
class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        a, doc = subset(Path(os.environ["JOHN_GUARD"]), tuple(guard.TICKS))
        cls.actor = a
        cls.clips = {c["name"]: c for c in doc["animations"]}
        cls.px = prop_scale(a, "LittleJohn")
        cls.world = {}
        cls.native = {}
        cls.tracks = {}
        cls.step = 4
        for c in a.a.animations:
            name = c.name
            clip = cls.clips[name]
            t, tr, mode = read_tracks(a, clip)
            if set(mode.values()) != {"LINEAR"} or clip["extras"]["loop"] != (
                name == guard.WAIT
            ):
                raise ValueError(f"Unexpected playback for {name}")
            dense = sample_tracks(a, c, tr, cls.step)
            cls.world[name] = world_matrices(a, dense)
            cls.native[name] = game_keys(clip["extras"], t) * cls.step
            cls.tracks[name] = tr

    @unittest.skipUnless(
        os.getenv("JOHN_PROVOKE"), "Set JOHN_PROVOKE for the input comparison"
    )
    def test_source_geometry_events_and_other_actions(self):
        check_source(self, Path(os.environ["JOHN_PROVOKE"]), guard.TICKS)

    def test_shared_poses(self):
        w = {k: v[self.native[k]] for k, v in self.world.items()}
        enter = w[guard.ENTER]
        np.testing.assert_allclose(enter[0], w[guard.WAIT][0], atol=2e-6)
        np.testing.assert_allclose(enter[2:], w[guard.HOLD], atol=2e-6)
        np.testing.assert_allclose(enter[[1, 0, 0]], w[guard.LEAVE], atol=2e-6)
        idle = w[guard.WAIT]
        np.testing.assert_allclose(idle, idle[::-1], atol=2e-6)
        end = self.native[guard.ENTER][1]
        np.testing.assert_allclose(
            self.world[guard.ENTER][: end + 1],
            self.world[guard.LEAVE][end::-1],
            atol=2e-6,
        )

    def test_interpolated_grip_and_joint_limits(self):
        for name, w in self.world.items():
            with self.subTest(name=name):
                right = check_grip(self, w, "Right")
                left = check_grip(self, w, "Left")
                np.testing.assert_allclose(right, 6.24, atol=0.02)
                self.assertGreater((right - left).min(), 17)
                if name == guard.ENTER:
                    self.assertLess(np.diff(left).max(), 0.002)
                    self.assertGreater(left[0] - left[-1], 5)
                for side in SIDES:
                    joint = side + "Hand"
                    base = Rotation.from_quat(
                        self.actor.nodes[self.actor.names[joint]].rotation
                    )
                    q = Rotation.from_quat(self.tracks[name][joint, "rotation"])
                    self.assertLess(np.rad2deg((q * base.inv()).magnitude()).max(), 35)
                for (joint, kind), values in self.tracks[name].items():
                    if kind == "rotation":
                        q = Rotation.from_quat(values)
                        self.assertLess(
                            np.rad2deg((q[1:] * q[:-1].inv()).magnitude()).max(),
                            5,
                            joint,
                        )

    def test_planted_soles_and_clearance(self):
        # The hold and return use the same positions and intervals as entry.
        for name in (guard.WAIT, guard.ENTER):
            with self.subTest(name=name):
                check_stance(self, self.world[name])


if __name__ == "__main__":
    unittest.main()
