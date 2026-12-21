"""Small regressions independent of the installed game data."""

import unittest

import numpy as np
from gaitfit import ANGLES, body, plant


class GaitTests(unittest.TestCase):
    def test_heading_from_projected_variance(self):
        for yaw in (0, 0.88, -0.46):
            variance = 10 + 125 * np.sin(ANGLES - yaw) ** 2
            measured, _, _ = body((np.full(16, -35), variance, np.zeros(16)))
            self.assertAlmostEqual(measured, yaw)

    def test_plant_across_cycle_boundary(self):
        points = np.zeros((32, 4, 3))
        points[:, :, 2] = np.tile(np.arange(16), 2)[:, None]
        plant(points, 16, [(2, 6), (6, 10), (14, 3), (2, 7)])
        np.testing.assert_allclose(points[:16], points[16:])
        contact = points[[30, 31, 0, 1, 2, 3], 2]
        np.testing.assert_allclose(contact[:, 1], 0)
        np.testing.assert_allclose(np.diff(contact[:, 2], 2), 0, atol=1e-10)
        self.assertTrue(np.all(points[11, :, 1] > 0))
