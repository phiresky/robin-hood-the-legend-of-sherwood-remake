"""Check the grip rig's mirrored bind geometry and skin blending."""

import unittest

import numpy as np

from halberd_hands import frame, grip_center, weights


class FingerTests(unittest.TestCase):
    def test_blending(self):
        points = np.array([[0, -d, 1] for d in np.arange(0, 8, 0.01)])
        w = weights(points, 1)
        self.assertTrue((w >= 0).all())
        np.testing.assert_allclose(w.sum(1), 1)
        self.assertTrue((np.diff(w @ np.arange(4)) >= -1e-10).all())
        np.testing.assert_array_equal(w[[0, -1]], [[1, 0, 0, 0], [0, 0, 0, 1]])

    def test_thumb(self):
        for sign in (-1, 1):
            np.testing.assert_array_equal(
                weights(np.array([[sign, -5, 2.4]]), sign), [[1, 0, 0, 0]]
            )

    def test_mirror(self):
        flip = np.diag([-1, 1, 1])
        np.testing.assert_allclose(frame("Left"), flip @ frame("Right") @ flip)
        np.testing.assert_allclose(grip_center("Left"), flip @ grip_center("Right"))
