import unittest
from types import SimpleNamespace

import numpy as np

from merry_restore import targets
from merry_restore_playback import attachment, shaft_path


class MerryGrips(unittest.TestCase):
    def test_staff_contacts_require_clearance_and_visible_prop(self):
        a = SimpleNamespace(names={"Pole": 0, "RightHand": 1, "LeftHand": 2})
        w = np.tile(np.eye(4), (4, 3, 1, 1))
        w[:, 1, 1, 3] = 0.1
        w[:, 2, 1, 3] = [-0.4, 0.15, -0.4, -0.4]
        w[2, 0, :3, :3] = 0
        w[3, 2, 2, 3] = 0.25
        roles, center, axis = targets(a, "MerryManB", "Left", w, 30.0)
        np.testing.assert_array_equal(roles, ["Pole", "", "", ""])
        np.testing.assert_allclose(center[0], [0, -12, 0])
        np.testing.assert_allclose(axis[0], [0, 1, 0])

    def test_shield_handle_sits_behind_disk(self):
        matrix = np.eye(4)[None]
        matrix[0, 2, 3] = 0.3
        point, axis = attachment(matrix, "Shield", 30.0, np.zeros((1, 3)))
        np.testing.assert_allclose(point, [[0, 0, 7.1]])
        np.testing.assert_allclose(axis, [[0, 1, 0]])

    def test_two_hands_share_one_shaft_without_pulling_it_lengthwise(self):
        points = np.array(
            [
                [[1.0, 5, 2], [1, -10, 2]],
                [[2, 6, 3], [8, -6, 9]],
                [[9, 8, 7], [3, -5, 2]],
            ]
        )
        axes = np.zeros_like(points)
        axes[:, :, 1] = 1
        active = np.array([[True, True], [True, False], [False, True]])
        direction, shift = shaft_path(points, axes, active, np.zeros((3, 3)))
        np.testing.assert_allclose(direction, axes[:, 0])
        np.testing.assert_allclose(shift, [[1, 0, 2], [2, 0, 3], [3, 0, 2]])
