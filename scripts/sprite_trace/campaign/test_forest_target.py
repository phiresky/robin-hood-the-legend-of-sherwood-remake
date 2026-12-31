"""Audit Robin's practice strike at native times and between exported keys."""

import os
import unittest

import numpy as np

import forest_target as target
from guard_restore_playback import read_tracks
from sprite_clock import game_keys
from test_forest_combat import StaffMotion


class TargetControls(unittest.TestCase):
    def test_strike_clock(self):
        frames = [[n - 1, 0, 0] for n in (2, 3, 2, 3, 2, 2, 2)]
        source = {"actionId": 139, "actionDone": 4, "frames": frames, "loop": False}
        target.check_clock(source)
        for key, value in (
            ("loop", True),
            ("actionDone", 3),
            ("actionId", 138),
            ("frames", frames[:-1]),
        ):
            with self.assertRaises(ValueError):
                target.check_clock({**source, key: value})
        frames[1][1] = 3
        with self.assertRaises(ValueError):
            target.check_clock(source)

    def test_recovery_keeps_cues_and_never_reverses(self):
        samples = np.linspace(0, 14, 1401)
        phase = target.recovery(samples)
        np.testing.assert_array_equal(target.recovery(target.TICKS), target.TICKS)
        self.assertGreater(np.diff(phase).min(), 0)
        self.assertLess(np.abs(phase - samples).max(), 0.1)

    def test_curve_repeats_and_rejects_bad_handles(self):
        data = target.controls()
        phase = target.TICKS[:-1].astype(float)
        origin, hip, staff, angles, knees, heel = target.curves(data, phase)
        for values in (origin, hip, staff, *angles.values(), knees, heel):
            np.testing.assert_allclose(
                values[[0, 1, 3]], values[[6, 5, 4]], atol=1.0e-6
            )
        for key, value in (
            ("staff", data["staff"][:-1]),
            ("swing", data["swing"][::-1]),
            ("heel", [0, 0, np.nan, 0]),
        ):
            with self.assertRaises(ValueError):
                target.curves({**data, key: value}, phase)


@unittest.skipUnless(os.getenv("FOREST_TARGET"), "Set FOREST_TARGET to the strike GLB")
class TargetPlayback(StaffMotion, unittest.TestCase):
    variable = "FOREST_TARGET"
    actions = (target.NAME,)

    previous = "FOREST_BEFORE_TARGET"

    def test_original_event_and_repeated_poses(self):
        clip = self.clips[target.NAME]
        target.check_clock(clip["extras"])
        times, _, mode = read_tracks(self.actor, clip)
        self.assertEqual(set(mode.values()), {"LINEAR"})
        ix = game_keys(clip["extras"], times)
        np.testing.assert_array_equal(times[ix], (target.TICKS / 25).astype("<f4"))
        w = self.poses[target.NAME]
        native = w[ix * self.samples]
        np.testing.assert_allclose(
            native[[0, 1, 3, 0]], native[[6, 5, 4, 7]], atol=2.0e-6
        )
        np.testing.assert_allclose(
            w[ix[6] * self.samples :],
            np.broadcast_to(w[0], w[ix[6] * self.samples :].shape),
            atol=2.0e-6,
        )

    def test_staff_follows_the_four_measured_lines(self):
        # Centers and signed unit axes triangulated across the 16 facings.
        expected = np.array(
            [
                [5.07781, 35.94092, 7.68983, 0.31795, -0.11004, -0.94170],
                [8.43088, 34.40424, -1.04362, 0.12665, 0.59851, -0.79104],
                [5.83943, 25.84554, 9.38459, 0.15352, 0.58492, -0.79643],
                [4.96987, 20.59233, 21.93044, 0.20034, 0.60758, -0.76857],
            ]
        )
        self.check_lines(target.NAME, target.TICKS[:4], expected, 0.6)


if __name__ == "__main__":
    unittest.main()
