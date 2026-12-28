import unittest

import numpy as np

from guard_bank import improved
from pixel_guard import _contact


class GuardBankTests(unittest.TestCase):
    def test_parry_uses_shared_poses_in_reverse_on_exit(self):
        from guard_parry import ENTER, EXIT, HOLD, LENGTHS, MATCHES, STRIKE

        self.assertEqual(MATCHES[ENTER][0], (STRIKE, 0))
        self.assertEqual(MATCHES[ENTER][-1], (HOLD, 0))
        self.assertEqual(MATCHES[EXIT], MATCHES[ENTER][-2::-1])
        for action, keys in MATCHES.items():
            self.assertEqual(len(keys), LENGTHS[action])
            for name, i in keys:
                self.assertIn(i, range(LENGTHS[name]))

    def test_spear_carried_in_left_hand_while_rising(self):
        def check(before, after, action="StandingUp"):
            live = np.ones(7, bool)
            tips = np.zeros((7, 2, 3))
            return _contact(
                "Guard B00",
                "Pole",
                (live, before, ~live, tips),
                (live, after, ~live, tips),
                np.arange(6),
                np.arange(1, 7),
                np.ones(6),
                action=action,
            )

        both = np.ones((7, 2))
        free = both.copy()
        free[:, 0] = 18
        self.assertIsNone(check(both, free))
        self.assertTrue(check(both, free, "StandingUpSword"))
        self.assertTrue(check(free, both))
        broken = free.copy()
        broken[3, 1] = 4
        self.assertTrue(check(free, broken))
        combat = free.copy()
        combat[5:] = both[5:]
        self.assertIsNone(check(both, combat, "StandingUpSword"))
        self.assertTrue(check(combat, free, "StandingUpSword"))
        for action in ("FallingBackUpright", "FallingBackSword"):
            swing = free.copy()
            swing[3, 0] = 8.5
            self.assertIsNone(check(both, swing, action))
            self.assertTrue(check(swing, broken, action))
            self.assertTrue(check(swing, combat, action))

    def test_color_gain_cannot_hide_a_worse_shape(self):
        scores = np.zeros((2, 2, 16, 9))
        scores[:, :, :, 0] = 80
        scores[:, :, :, 1] = 20
        scores[0, :, :, 5] = 80 * 100
        self.assertTrue(improved(scores))
        scores[1, 1, :, 1] += 1
        self.assertFalse(improved(scores))
        self.assertFalse(improved(scores[::-1]))
