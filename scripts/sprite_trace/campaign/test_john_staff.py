import unittest

import numpy as np
from scipy.spatial.transform import Rotation

from john_staff import clearance
from john_staff_audit import sample_native
from john_staff_motion import untwist


class StaffTests(unittest.TestCase):
    def test_back_support_leaves_space_for_radius(self):
        points = np.array([[0, 0.3, -0.4, 0], [0, 2, 4, 8], [-1, -1.7, -1.6, -2.0]])
        for bias in (-1.0, 0.0, 1.0):
            offset, slope = clearance(points, bias)
            x, y, z = points
            separation = (z + offset - y * slope) / np.sqrt(1 + slope**2)
            self.assertTrue((separation > 0).all())
            self.assertTrue((np.hypot(x, separation) > 0.936).all())

    def test_untwist_follows_both_ends(self):
        r = Rotation.random(40, rng=42)
        fixed = untwist(r)
        np.testing.assert_allclose(
            r.as_matrix()[:, :, 1], fixed.as_matrix()[:, :, 1], atol=1.0e-6
        )
        np.testing.assert_allclose(
            (fixed[:-1].inv() * fixed[1:]).as_quat()[:, 1], 0.0, atol=1.0e-6
        )

    def test_common_sampling_preserves_extra_and_step_keys(self):
        t = np.array([0.0, 0.1, 0.4, 0.6])
        axis = Rotation.from_euler("x", [[0], [0.1], [0.4], [0.6]])
        tr = {
            ("Staff", "rotation"): axis.as_quat(),
            ("Staff", "scale"): np.repeat(np.arange(4)[:, None], 3, axis=1),
        }
        inter = {("Staff", "rotation"): "LINEAR", ("Staff", "scale"): "STEP"}
        sampled = sample_native(t, tr, inter, [0, 2, 3], 4)
        angles = Rotation.from_quat(sampled["Staff", "rotation"]).magnitude()
        np.testing.assert_allclose(angles, [0, 0.1, 0.2, 0.3, 0.4, 0.45, 0.5, 0.55])
        np.testing.assert_array_equal(
            sampled["Staff", "scale"][:, 0], [0, 1, 1, 1, 2, 2, 2, 2]
        )
