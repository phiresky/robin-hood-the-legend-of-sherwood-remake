"""Regressions for arm length, shaft roll and retained fall timestamps."""

import unittest

import numpy as np
from guard_restore_ik import unit
from guard_restore_pole import ORIENTATION, POSITION, SCALE
from guard_restore_prone import (
    FALL,
    HALBERD,
    SPEAR,
    SPEAR_TIMES,
    indices,
    interpolate,
    place,
)
from guard_restore_prone_ik import elbow
from scipy.spatial.transform import Rotation


class GuardFallTests(unittest.TestCase):
    def test_swivel_preserves_both_arm_lengths(self):
        starts = np.array([[0, 1, 7], [2, 3, 1]])
        wrists = starts + [0, 6, 0]
        guide = starts + [4, 3, 0]
        solved = elbow(starts, wrists, 5, 5, guide)
        np.testing.assert_allclose(solved, guide)
        rotated = elbow(starts, wrists, 5, 5, guide, 90)
        np.testing.assert_allclose(rotated, starts + [0, 3, -4], atol=1.0e-6)
        for anchor in (starts, wrists):
            np.testing.assert_allclose(np.linalg.norm(rotated - anchor, axis=1), 5)

    def test_unreachable_and_ambiguous_targets_are_rejected(self):
        origin = np.zeros((1, 3))
        with self.assertRaisesRegex(ValueError, "Unreachable"):
            elbow(origin, origin + [0, 11, 0], 4, 6, [2, 4, 0])
        with self.assertRaisesRegex(ValueError, "Degenerate"):
            elbow(origin, origin + [0, 6, 0], 4, 6, [0, 3, 0])

    def test_axes_are_normalized_without_changing_pole_scale_or_roll(self):
        rotation = Rotation.from_rotvec(
            [[0, 17, 0], [0, 31, 0], [0, 43, 0]], degrees=True
        )
        scale = np.full((3, 3), 0.91)
        tracks = {
            POSITION: np.zeros((3, 3)),
            ORIENTATION: rotation.as_quat(),
            SCALE: scale.copy(),
        }
        place(tracks, [0, 2], [[0, 4, 8], [4, 2, 6]], [[0, 1, 0], [0, 2, 2]], 2)
        after = Rotation.from_quat(tracks[ORIENTATION]).as_matrix()
        np.testing.assert_allclose(after[:2], rotation.as_matrix()[:2], atol=1.0e-6)
        expected = (
            Rotation.from_euler("x", 45, degrees=True).as_matrix()
            @ rotation.as_matrix()[2]
        )
        np.testing.assert_allclose(after[2], expected, atol=1.0e-6)
        np.testing.assert_array_equal(tracks[SCALE], scale)
        np.testing.assert_array_equal(
            tracks[POSITION], [[0, 2, 4], [0, 0, 0], [2, 1, 3]]
        )

    def test_interpolate_uses_elapsed_time_and_shortest_rotation(self):
        times = np.array([0, 0.1, 0.2, 0.5, 0.6])
        keys = np.array([1, 3])
        v = np.tile([0.0, 2.0, 4.0], (5, 1))
        v[3] += 4
        interpolate(v, times, keys, False)
        np.testing.assert_allclose(v[2], [1, 3, 5])
        np.testing.assert_allclose(v[[0, 4]], [[0, 2, 4], [0, 2, 4]])
        q = Rotation.from_rotvec(
            [[0, 0, 0], [0, 0, 0], [0, 0, 0], [120, 0, 0], [0, 0, 0]], degrees=True
        ).as_quat()
        q[3] *= -1
        interpolate(q, times, keys, True)
        np.testing.assert_allclose(
            np.degrees(Rotation.from_quat(q).magnitude()), [0, 0, 30, 120, 0]
        )

    def test_control_points_include_every_native_frame(self):
        self.assertEqual(len(SPEAR) + 1, len(SPEAR_TIMES))
        for controls in ([0, *[t for t, *_ in HALBERD]], SPEAR_TIMES):
            times = np.asarray(controls, dtype="f")
            self.assertTrue(np.all(np.diff(times) > 0))
            np.testing.assert_allclose(times[indices(times, FALL)], FALL, atol=0.00001)
            with self.assertRaisesRegex(ValueError, "smooth bank"):
                indices(np.asarray(FALL), controls)
        for center, direction, grips in SPEAR:
            self.assertEqual(len(center), 3)
            self.assertTrue(np.all(np.isfinite(unit(np.asarray(direction)))))
            self.assertGreater(grips[0][0] - grips[1][0], 4.0)


if __name__ == "__main__":
    unittest.main()
