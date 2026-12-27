"""Check the fitter's derivatives independently of any campaign assets."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import sequence_fit as fit


class SequenceFitTest(unittest.TestCase):
    def test_silhouette_derivative(self):
        points = np.array(
            [
                [[0.09, -0.12, 0.17], [0.11, 0.13, -0.15]],
                [[-0.08, 0.09, 0.19], [0.16, -0.16, 0.11]],
            ]
        )
        weights = np.array([1.3, 0.48])
        images = np.zeros((2, 16, 8, 8))
        images[0, ::2, 4, 3] = 1
        images[1, 1::2, 3, 4] = 1

        def value(p):
            return fit.silhouette_loss(p, weights, images)

        _, grad = value(points)
        for pos in np.ndindex(points.shape):
            dx = np.zeros_like(points)
            dx[pos] = 0.002
            numeric = (value(points + dx)[0] - value(points - dx)[0]) / 0.004
            self.assertAlmostEqual(grad[pos], numeric, delta=0.002)

    def test_temporal_derivative(self):
        rng = np.random.default_rng(42)
        for loop in (True, False):
            for count in (1, 2, 7):
                x = rng.normal(size=(count, 3, 3))
                step = rng.normal(size=x.shape)
                _, grad = fit.smooth(x, loop)

                def energy(t, x=x, step=step, loop=loop):
                    return fit.smooth(x + t * step, loop)[0]

                self.assertAlmostEqual(
                    np.sum(step * grad), (energy(1e-5) - energy(-1e-5)) / 2e-5, places=7
                )

    def test_staff_extends_beyond_window(self):
        clip = SimpleNamespace(name="lift", extras={"actionId": 1, "frames": [0]})
        frames = [[(0, -1, None)] for _ in range(15)] + [[(-91, -92, None)]]
        with (
            patch.object(fit, "embedded_frames", return_value=frames),
            patch.object(fit, "load", return_value=(None, np.ones((1, 1)))),
        ):
            masks = fit.masks("carrier", clip)
        center = masks.shape[2] // 2
        self.assertEqual(masks.sum(), 16)
        self.assertTrue(masks[0, 0, center - 1, center])
        self.assertTrue(masks[0, 15, center - 92, center - 91])

    def test_partial_carry_reverts_only_that_sequence(self):
        from sequence_pair import HOLD, LOWER, RAISE, WALK, coherent_actions

        carried = {"BeingLiftedJohn", "BeingDroppedJohn", "BeingCarriedJohn"}
        rejected = {
            "BeingLiftedC",
            "BeingDroppedC",
            "BeingCarriedC",
            HOLD,
            LOWER,
            RAISE,
            WALK,
        }
        keep = carried | {"WalkingUpright"}
        all_actions = keep | rejected
        self.assertEqual(
            coherent_actions(all_actions - {LOWER, "BeingLiftedC"}, all_actions), keep
        )
        self.assertEqual(coherent_actions(all_actions, all_actions), all_actions)

    def test_direction_count(self):
        with self.assertRaises(ValueError):
            fit.silhouette_loss(
                np.zeros((1, 2, 3)), np.ones(2), np.zeros((1, 15, 4, 4))
            )
