"""A direction and midpoint alone do not describe the visible staff ends."""

import unittest

import numpy as np

from staff_tip_trace import PROJECTION, consensus, errors, line


class TipTrace(unittest.TestCase):
    def setUp(self):
        self.center = np.array([4.5, 37.0, 12.5])
        self.axis = np.array([0.6, 0.8, 0.0])
        self.original = self.center, self.axis, 70.0

    def test_equal_axes_can_still_miss_both_tips(self):
        x = errors(self.original, (self.center, -self.axis, 73.08))
        np.testing.assert_allclose(x, [70, 73.08, 0, 0, 1.54, 1.54], atol=1e-6)

    def test_fixed_lower_tip_and_longer_upper_end(self):
        x = errors(self.original, (self.center + 1.5 * self.axis, self.axis, 73.0))
        np.testing.assert_allclose(x, [70, 73, 1.5, 0, 0, 3], atol=1e-6)

    def test_right_angle(self):
        x = errors(self.original, (self.center, np.array([0.0, 0.0, 1.0]), 70.0))
        self.assertAlmostEqual(x[3], 90)
        np.testing.assert_allclose(x[4:], 35 * np.sqrt(2))

    def test_must_have_sixteen_views(self):
        with self.assertRaisesRegex(ValueError, "sixteen"):
            line([], 74)

    def test_require_three_agreeing_views(self):
        samples = [(30, 0.9, 0.8), (30, 0.93, 0.87), (15, 0.91, 0.83)]
        self.assertIsNone(consensus(samples[:2]))
        self.assertIsNone(consensus(samples))
        samples += [(30, 0.7, 0.49), (41, 0.98, 0.88)]
        self.assertAlmostEqual(consensus(samples), 30)

    def test_one_sided_shift_with_overlapping_silhouettes(self):
        y, x = np.indices((110, 110))
        points = np.stack((x - 55.5, y - 79.5), axis=-1)

        def sheet(start, stop):
            views = []
            for d, camera in enumerate(PROJECTION):
                origin = camera @ self.center
                slope = camera @ self.axis
                t = (points - origin) @ slope / (slope @ slope)
                # Another thin object extends past the tip in four facings.
                a = np.clip(t, start - (8 if d in (0, 3, 7, 12) else 0), stop)
                offset = points - origin - a[..., None] * slope
                mask = np.linalg.norm(offset, axis=2) < 0.95
                views.append((None, mask, -56, -80))
            return views

        a = line(sheet(-35, 35), 74)
        b = line(sheet(-35, 38), 74)
        self.assertIsNotNone(a)
        self.assertIsNotNone(b)
        result = errors(a, b)
        self.assertLess(result[-2], 0.35)
        self.assertAlmostEqual(result[-1], 3, delta=0.4)


if __name__ == "__main__":
    unittest.main()
