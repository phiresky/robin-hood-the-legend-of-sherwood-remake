"""Regression cases for the campaign contact pass."""

import unittest

from grip_cast import by_action, classify, contact


class GripScreen(unittest.TestCase):
    def test_turn_veto_beats_stance_gain(self):
        old = {"max_deg": 130, "drift_px": 8}
        self.assertFalse(classify(old, {"max_deg": 162, "drift_px": 1}))
        self.assertTrue(classify(old, {"max_deg": 133, "drift_px": 1}))
        self.assertIsNone(classify(old, old))

    def test_exit_snap_veto(self):
        self.assertFalse(
            classify(
                {"entry_relative_px": 26, "exit_relative_px": 7},
                {"entry_relative_px": 7, "exit_relative_px": 13},
            )
        )

    def test_weapon_keys_and_stow(self):
        rows = [
            {
                "action": "Lift",
                "frame": 1,
                "weapon": name,
                "attachment": "hand",
                "grip_gap_px": 1,
            }
            for name in ("Shield", "Sword")
        ]
        before = by_action(rows)["Lift"]
        for state, result in (("possible_stow", None), ("check_gap", False)):
            candidate = by_action(
                [rows[0], dict(rows[1], attachment=state, grip_gap_px=14)]
            )["Lift"]
            self.assertIs(contact(before, candidate), result)
        aligned = by_action([dict(rows[0], grip_gap_px=0)])["Lift"]
        self.assertTrue(contact(before, aligned))
