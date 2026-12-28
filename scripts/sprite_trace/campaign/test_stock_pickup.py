import unittest

import numpy as np

from pixel_guard import ALERT_RELEASES, GESTURE_BUTTS, GESTURE_TIPS, _contact
from stock_bottle import bottle
from stock_pickup import KEYS


class PickupTests(unittest.TestCase):
    def test_fast_crossing_requires_both_endpoints_and_palm(self):
        for name in ("Searching", "DrinkingAle", "WakingUp"):
            n = len(KEYS[name])
            visible = np.ones(n, dtype=bool)
            old = np.zeros((n, 2, 3))
            gaps = np.column_stack([ALERT_RELEASES[name], np.zeros(n)])
            ends = np.stack([GESTURE_BUTTS[name], GESTURE_TIPS[name]], axis=1)
            start = np.arange(n - 1)

            def check(
                ends=ends, gaps=gaps, visible=visible, start=start, old=old, name=name
            ):
                return _contact(
                    "Crossbowman00",
                    "Crossbow",
                    (visible, gaps.copy(), ~visible, old),
                    (visible, gaps, ~visible, ends),
                    start,
                    start + 1,
                    np.ones_like(start),
                    action=name,
                )

            self.assertIsNone(check())
            for j in (0, 1):
                ends[1, j, 0] += 5
                self.assertIsNotNone(check())
                ends[1, j, 0] -= 5
            gaps[1, 1] = 6
            self.assertIsNotNone(check())

    def test_pickup_positions_repeat_with_different_timing(self):
        self.assertEqual(KEYS["Searching"][:4], list(KEYS["DrinkingAle"][:4]))
        self.assertEqual(KEYS["WakingUp"][2:6], [3, 2, 3, 2])
        self.assertEqual(KEYS["LookingRightAlerted"], KEYS["LookingRightAlerted"][::-1])

    def test_bottle_is_centered_on_grip_and_has_closed_surface(self):
        import trimesh

        v, normal, color, faces = bottle(32)
        mesh = trimesh.Trimesh(v, faces, process=False)
        self.assertTrue(mesh.is_volume)
        np.testing.assert_allclose(np.linalg.norm(normal, axis=1), 1, atol=1e-6)
        np.testing.assert_allclose(mesh.bounds[:, 1] * 32, [-4.8, 3.65])
        self.assertEqual(color.shape, v.shape)
