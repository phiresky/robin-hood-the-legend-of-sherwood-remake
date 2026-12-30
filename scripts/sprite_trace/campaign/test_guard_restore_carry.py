"""Check arm reach, analytic shaft clearance and the loop seam."""

import unittest

import numpy as np
from guard_restore_carry import PATROL, envelope, loaded_arm, support
from guard_restore_ik import apply, exp, transpose


class GuardCarryTests(unittest.TestCase):
    def test_roll_preserves_wrist_rotation_and_exactly_moves_grip(self):
        points = np.array(
            [[0, 0, 0], [-4, 0, 0], [-6, -7, -2], [-5, -4, 6]], dtype=float
        )
        anchors = np.repeat(points[None], 3, axis=0)
        angles = np.arange(36).reshape(3, 4, 3) * 0.02
        bases = exp(angles)
        shifts = np.array([[0, 0, 0], [-0.3, 0.22, 0.08], [-0.11, 0.09, 0.04]])
        pose = loaded_arm(anchors, bases, np.array([0, 0.5, 1]), shifts)
        np.testing.assert_allclose(pose[:, 3], bases[:, 3])
        np.testing.assert_allclose(pose[0], bases[0], atol=1e-10)
        delta = (pose @ transpose(bases))[:, :-1]
        links = np.diff(anchors, axis=1)
        moved = apply(delta, links)
        np.testing.assert_allclose(
            np.linalg.norm(moved, axis=2), np.linalg.norm(links, axis=2)
        )
        np.testing.assert_allclose(
            anchors[:, 0] + moved.sum(1), anchors[:, -1] + shifts
        )

    def test_tangent_includes_shaft_radius_and_ignores_off_axis_vertices(self):
        vertices = np.array([[0.3, 1, 0.4], [2, 1, 0.8], [5, 1, 0]])
        height = support(vertices, [0, 1, 0], [1, 0, 0], np.array([0.5, 0.5, 0]))
        self.assertAlmostEqual(height, 0.6)
        clear = support(
            vertices - [1, 0, 0], [0, 1, 0], [1, 0, 0], np.array([0.5, 0.5, 0])
        )
        self.assertAlmostEqual(clear, -0.4)
        inactive = support(vertices, [0, 1, 0], [1, 0, 0], np.zeros(3))
        self.assertEqual(inactive, 0.0)

    def test_filter_wraps_only_loops_and_ignores_the_duplicate(self):
        times = np.arange(10) * 0.04
        values = np.zeros(10)
        values[-2] = 1
        values[-1] = 200
        loop = envelope(times, values, True)
        once = envelope(times, values, False)
        self.assertAlmostEqual(loop[-1], loop[0])
        self.assertAlmostEqual(once[-1], once[-2])
        self.assertTrue(0.1 < loop[0] < 0.5)
        self.assertLess(once[0], 0.001)
        uneven = np.array([0.0, 0.01, 0.02, 0.15, 0.18])
        np.testing.assert_allclose(envelope(uneven, np.full(5, 0.4), False), 0.4)

    def test_alerted_and_two_handed_actions_are_not_carrying(self):
        self.assertIn("WalkingStairs", PATROL)
        self.assertIn("Turning", PATROL)
        self.assertNotIn("TurningAlerted", PATROL)
        self.assertNotIn("WalkingStairsAlerted", PATROL)
        self.assertNotIn("TransitionRunningUprightWalkingUpright", PATROL)


if __name__ == "__main__":
    unittest.main()
