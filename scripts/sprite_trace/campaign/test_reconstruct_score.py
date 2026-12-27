"""Small synthetic fixtures for the held-out comparison."""

import unittest

import numpy as np
from reconstruct_score import _rendered, measure, sample


class SamplingTests(unittest.TestCase):
    def test_selects_diverse_actions_independent_of_order(self):
        names = ["WaitingUprightBored", "Walking", "Running", "Turning", "Dying"]
        names.extend(f"Parrying{i}" for i in range(24))
        actions = {n: {"directions": 16, "poses": 9} for n in names}
        actions["Climbing"] = {"directions": 8, "poses": 10}
        poses = sample(actions)
        self.assertEqual(poses, sample(dict(reversed(actions.items()))))
        self.assertEqual(len({name for name, _ in poses}), 16)
        self.assertIn(("Turning", 4), poses)
        self.assertIn(("Dying", 4), poses)
        self.assertTrue(all(name in names[3:] for name, _ in poses))

    def test_special_bank_samples_multiple_frames(self):
        poses = sample({"Dying": {"directions": 16, "poses": 24}})
        self.assertEqual(len(set(poses)), 16)
        self.assertIn(("Dying", 0), poses)
        self.assertIn(("Dying", 23), poses)


class MeasurementTests(unittest.TestCase):
    def setUp(self):
        self.rgb = np.full((2, 2, 3), 100, "u1")
        self.mask = np.ones((2, 2), bool)
        self.sprite = (self.rgb, self.mask, -1, -2)

    def test_distinguishes_sprite_from_shadow_and_background(self):
        frame = (bytes([0, 251, 0, 0, 0, 255, 1, 0, 255]), 3, 1, -1, -3)
        _, mask, x, y = _rendered(frame)
        self.assertEqual((x, y), (-1, -3))
        self.assertEqual(mask.tolist(), [[False, False, True]])

    def test_position_is_not_recentred(self):
        other = (self.rgb, self.mask, 0, -2)
        np.testing.assert_allclose(measure(self.sprite, other), [1 / 3, 0, 0, 0.5])
        np.testing.assert_allclose(measure(other, self.sprite), [1 / 3, 0, 0, 0.5])

    def test_crop_and_backdrop_do_not_change_scores(self):
        other = (
            np.pad(self.rgb, ((0, 0), (2, 0), (0, 0))),
            np.pad(self.mask, ((0, 0), (2, 0))),
            -3,
            -2,
        )
        np.testing.assert_allclose(measure(self.sprite, other), [1, 0, 0, 0])

    def test_disjoint_has_max_channel_error(self):
        other = (self.rgb, self.mask, 2, -2)
        iou, rgb, _, edge = measure(self.sprite, other)
        self.assertEqual((iou, rgb), (0, 255))
        self.assertEqual(edge, 2.5)

    def test_brightness_difference_and_contrast(self):
        rgb = self.rgb.copy()
        rgb[0] = 50
        rgb[1] = 150
        np.testing.assert_allclose(
            measure(self.sprite, (rgb, self.mask, -1, -2)), [1, 50, 50, 0], atol=1e-4
        )
