"""Regression tests for the native-to-supersample coordinate convention."""

import unittest

import numpy as np
from contour_shape import edge_offsets, split


class ContourTests(unittest.TestCase):
    def test_cumulative_face_limits(self):
        from contour_shape import unsafe_faces

        base = np.tile([0.0, 0.0, 1.0], (5, 1))
        trial = np.array(
            [[0, 0, 1], [0, 0, -1], [0, 0, 0.4], [0, 0, 2], [0.95, 0, 0.2]]
        )
        np.testing.assert_array_equal(
            unsafe_faces(base, trial), [False, True, True, True, True]
        )

    def test_refined_split_skips_occluded_passengers(self):
        actions = {
            a: {"directions": 16, "poses": 4}
            for a in [
                "WaitingUpright",
                "BeingCarriedLittleJohn",
                "BeingLiftedPeasantC",
                "BeingDroppedLittleJohn",
            ]
        }
        train, _ = split(actions, 0)
        self.assertFalse(any(name.startswith("Being") for name in train))

    def test_right_edge(self):
        # The rightmost native pixel is at x=0. The last covered subpixel
        # at x=0.75 has its outward edge at x=1.
        mask = np.ones((7, 5), bool)
        actual = edge_offsets(
            mask,
            -4,
            -3,
            np.array([15, 17, 19]),
            np.full(3, 16),
            np.tile([1, 0], (3, 1)),
            32,
        )
        np.testing.assert_allclose(actual, [1, 0, -1])

    def test_lower_edge(self):
        mask = np.ones((5, 7), bool)
        actual = edge_offsets(
            mask,
            -3,
            -5,
            np.full(3, 15),
            np.array([13, 15, 17]),
            np.tile([0, 1], (3, 1)),
            32,
        )
        np.testing.assert_allclose(actual, [1, 0, -1])

    def test_training_excludes_validation(self):
        actions = {f"Transition{n}": {"directions": 16, "poses": 4} for n in range(60)}
        actions["WaitingHidden"] = {"directions": 16, "poses": 1}
        train, test = split(actions)
        self.assertEqual(len(train), 30)
        self.assertTrue(test)
        self.assertFalse(train.keys() & test.keys())
        self.assertNotIn("WaitingHidden", train)
        self.assertEqual(split(dict(reversed(actions.items()))), (train, test))
