"""Check the grip rig's mirrored bind geometry and skin blending."""

import unittest

import numpy as np

from halberd_hands import contacts, frame, grip_center, weights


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

    def test_run_uses_both_hands(self):
        points = np.array([[9, 0, 0], [0, 0, 9]])
        axes = np.array([[0, 1, 0], [0, 0, 0]])
        for spear in (False, True):
            for side in ("Right", "Left"):
                mask = contacts(
                    points,
                    np.zeros_like(points),
                    axes,
                    {"RunningUpright": slice(0, 2)},
                    side,
                    spear,
                )
                np.testing.assert_array_equal(mask, [True, False])

    def test_collapse_releases_only_halberd(self):
        points = np.full((8, 3), 9.0)
        points[5:] = 0
        axes = np.tile([0.0, 1.0, 0.0], (8, 1))
        spans = {"DyingSword": slice(0, 8)}
        for side in ("Right", "Left"):
            for spear in (True, False):
                mask = contacts(points, np.zeros_like(points), axes, spans, side, spear)
                np.testing.assert_array_equal(mask, np.arange(8) < (8 if spear else 5))

    def test_primary_grip_changes_with_weapon(self):
        points = np.array([[0, 1, 0], [9, 0, 0], [0, 2, 0], [0, 0, 0]])
        origin = np.zeros_like(points)
        axes = np.tile([0, 1, 0], (4, 1))
        axes[3] = 0
        spans = {
            "ClimbingLadderUp": slice(0, 1),
            "FallingInHole": slice(1, 2),
            "WriggleUnderNet": slice(2, 4),
        }
        for spear in (False, True):
            for side in ("Right", "Left"):
                main = (side == "Left") == spear
                held = contacts(points, origin, axes, spans, side, spear)
                np.testing.assert_array_equal(held, [main, True, main, False])
