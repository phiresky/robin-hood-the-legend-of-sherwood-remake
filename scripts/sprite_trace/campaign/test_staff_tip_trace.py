"""A direction and midpoint alone do not describe the visible staff ends."""

import unittest

import numpy as np

from staff_tip_trace import PROJECTION, consensus, errors, exposed, line, visible_error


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

    def test_staff_crossing_body_beside_second_weapon(self):
        y, x = np.indices((92, 100))
        p = np.stack((x - 49.5, y - 43.5), axis=-1)
        center = np.array([-0.61, -0.58, -8.25])
        axis = np.array([0.46, 0.01, -0.89])
        axis /= np.linalg.norm(axis)
        other = np.array([-0.21, 0.06, -0.93])
        other /= np.linalg.norm(other)

        def part(camera, origin, direction, half, radius):
            v = p - camera @ origin
            a = camera @ direction
            along = np.clip((v @ a) / (a @ a), -half, half)
            return np.linalg.norm(v - along[..., None] * a, axis=2) < radius

        for width in (0.81, 0.97, 1.14):
            rows = []
            for camera in PROJECTION:
                rod = part(camera, center, axis, 34.49, 0.89)
                body = part(camera, center, axis, 14, 5.9)
                bow = part(camera, center + [13, 1, 0], other, 21, width)
                rows.append((None, rod | body | bow, -50, -44))
            found = line(rows, 74)
            self.assertIsNotNone(found)
            self.assertLess(errors((center, axis, 70), found)[-1], 0.35)

    def test_require_three_agreeing_views(self):
        samples = [(30, 0.9, 0.8), (30, 0.93, 0.87), (15, 0.91, 0.83)]
        self.assertIsNone(consensus(samples[:2]))
        self.assertIsNone(consensus(samples))
        samples += [(30, 0.7, 0.49), (41, 0.98, 0.88)]
        self.assertAlmostEqual(consensus(samples), 30)

    def blocked(self, sign=1, shift=0.0):
        y, x = np.indices((118, 118))
        p = np.stack((x - 58.5, y - 58.5), axis=-1)
        views = []
        for camera in PROJECTION:
            axis = camera @ self.axis
            q = p - axis * shift
            t = np.clip((q @ axis) / (axis @ axis), -34.5, 34.5)
            shaft = np.linalg.norm(q - t[..., None] * axis, axis=2) < 0.9
            # A broad boot protrudes beyond a tip along the shaft axis.
            boot = np.linalg.norm(q - 39 * sign * axis, axis=2) < 6
            views.append((None, shaft | boot, -59, -59))
        return views

    def test_boot_cannot_inflate_length(self):
        for sign in (-1, 1):
            views = self.blocked(sign)
            self.assertIsNone(line(views, 70))
            point, outward = exposed(views, 70)
            np.testing.assert_allclose(point, -35 * sign * self.axis, atol=0.42)
            np.testing.assert_allclose(outward, -sign * self.axis, atol=0.026)

    def test_compare_only_the_end_visible_in_both(self):
        left, right = self.blocked(), self.blocked(-1)
        self.assertIsNone(visible_error(None, None, left, right, 70))
        both = 2 * self.axis, -self.axis, 70
        for args in [
            (None, both, left, None),
            (both, None, None, left),
            (None, None, left, self.blocked(shift=2)),
        ]:
            angle, delta = visible_error(*args, 70)
            self.assertLess(angle, 1)
            self.assertAlmostEqual(delta, 2, delta=0.45)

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
