import unittest

import numpy as np
from scipy.spatial.transform import Rotation

from john_restore import grip, relax, reorient


class StaffContact(unittest.TestCase):
    def test_draw_and_holster_match(self):
        for side, expected in (
            ("Right", [0, 1, 1, 1, 1, 1, 1, 1]),
            ("Left", [0, 0, 0, 0, 0, 0, 0, 1]),
        ):
            np.testing.assert_array_equal(
                grip("TransitionRaisingSword", side, 8), expected
            )
            np.testing.assert_array_equal(
                grip("TransitionLoweringSword", side, 8), expected[::-1]
            )

    def test_free_gestures_keep_their_own_tracks(self):
        for action in ("UsingLever", "ExtractingArrowSword", "Provoking"):
            self.assertTrue(grip(action, "Right", 8).all())
            self.assertFalse(grip(action, "Left", 8).any())
        for side in ("Right", "Left"):
            self.assertFalse(grip("WalkingUpright", side, 8).any())
            self.assertTrue(grip("StrikingRoundRightSword", side, 8).all())

    def test_end_swap_requires_two_grips(self):
        shaft = Rotation.from_euler("x", [[0], [180], [180]], degrees=True).as_matrix()
        right = np.array([[0, 1, 0]] * 3)
        mask = reorient(shaft, right, -right, np.array([True, True, False]))
        np.testing.assert_array_equal(mask, [False, True, False])

    def test_smoothing_keeps_station_and_axis(self):
        anchors = np.zeros((3, 4, 3))
        anchors[:, :, 0] = [0, 2, 6, 9]
        base = np.tile(np.eye(3), (3, 4, 1, 1))
        pose = base.copy()
        pose[1, 1] = Rotation.from_rotvec([1.3, 0, 0]).as_matrix()
        targets = np.tile([10.0, 0.0, 0.0], (3, 1))
        directions = np.tile([0.0, 1.0, 0.0], (3, 1))
        moved = relax(
            anchors,
            base,
            np.array([1.0, 0.0, 0.0]),
            np.array([0.0, 1.0, 0.0]),
            targets,
            directions,
            np.eye(3),
            np.arange(3),
            pose,
        )
        self.assertLess(Rotation.from_matrix(moved[1, 1]).magnitude(), 1.3)
        np.testing.assert_allclose(moved[:, -1, :, 1], directions, atol=0.0001)
        np.testing.assert_allclose(
            (moved[:, :, :, 0] * np.array([2, 4, 3, 1])[None, :, None]).sum(1),
            targets,
            atol=0.001,
        )
