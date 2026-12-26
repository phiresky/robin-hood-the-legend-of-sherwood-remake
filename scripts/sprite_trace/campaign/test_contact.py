"""Check which clips are edited and which are read only."""

import unittest
from unittest.mock import patch

from contact_cast import select


class ContactTests(unittest.TestCase):
    def test_guard_references_are_read_only(self):
        names = {
            "WaitingUpright",
            "WakingUp",
            "BeingLiftedLittleJohn",
            "ExtractingArrowSword",
            "LeaningOut",
            "Walking",
        }
        selected, _, refs = select("Guard B00", names)
        self.assertEqual(selected, names - {"Walking", "WaitingUpright"})
        self.assertEqual(refs, ("WaitingUpright",))

    def test_long_jump_only_uses_robins_measurements(self):
        actions = {"JumpingLongSword", "WaitingHidden"}
        self.assertEqual(select("RobinHood", actions)[0], {"JumpingLongSword"})
        self.assertFalse(select("RobinTown", actions)[0])

    def test_conflicting_solvers_are_rejected(self):
        with (
            patch(
                "contact_cast.jump_robin.select", return_value=({"WakingUp"}, None, ())
            ),
            self.assertRaisesRegex(ValueError, "multiple solvers"),
        ):
            select("Archer00", {"WakingUp"})
