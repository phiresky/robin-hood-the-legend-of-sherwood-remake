import unittest

import numpy as np

from guard_bank import improved
from pixel_guard import _contact


class GuardBankTests(unittest.TestCase):
    def test_low_parry_jump_needs_both_grips_and_the_overhead_blade(self):
        from pixel_guard import vault_takeoff

        hips = np.zeros((7, 3))
        hips[:, 1] = [24, 22, 42, 32, 32, 21, 27]
        ends = np.zeros((7, 2, 3))
        ends[2] = [[-40, 41, 19], [36, 76, 15]]
        pole = (np.ones(7, bool), np.ones((7, 2)), None, ends)
        self.assertTrue(vault_takeoff(hips, pole))
        self.assertFalse(vault_takeoff(hips, pole, "Guard B"))
        spear = ends.copy()
        spear[2] = [[-30, 38, -3], [16, 69, 33]]
        self.assertTrue(vault_takeoff(hips, (*pole[:3], spear), "Guard B"))
        self.assertFalse(vault_takeoff(hips[:-1], pole))
        self.assertFalse(vault_takeoff(np.roll(hips, 1, axis=0), pole))
        hips[2, 0] = 8
        self.assertFalse(vault_takeoff(hips, pole))
        hips[2, 0] = 0
        pole[1][2, 1] = 4
        self.assertFalse(vault_takeoff(hips, pole))
        pole[1][2, 1] = 1
        ends[2] = ends[2, ::-1]
        self.assertFalse(vault_takeoff(hips, pole))

    def test_charge_requires_one_free_hand_for_one_key(self):
        from pixel_guard import charge_release

        shown = np.ones(10, bool)
        gaps = np.ones((10, 2))
        gaps[2, 1] = 10
        self.assertTrue(charge_release(shown, gaps))
        self.assertFalse(charge_release(shown, gaps, "Guard B"))
        spear = np.ones_like(gaps)
        spear[2:4, 0] = 9
        self.assertTrue(charge_release(shown, spear, "Guard B"))
        self.assertFalse(charge_release(shown, spear))
        spear[3, 0] = 1
        self.assertFalse(charge_release(shown, spear, "Guard B"))
        self.assertFalse(charge_release(shown, gaps[:, ::-1]))
        self.assertFalse(charge_release(shown, np.roll(gaps, 1, axis=0)))
        gaps[3, 1] = 6
        self.assertFalse(charge_release(shown, gaps))

    def test_lean_endpoints_depend_on_uniform_family(self):
        from scripts.sprite_trace.campaign.temporal_audit import neighbors

        names = {"WaitingUpright", "WaitingAlerted", "LeaningOut"}
        for bank in ("Archer00", "Guard A04", "Guard B", "Soldier A03", "Soldier B01", "Crossbowman05", "Officer03", "Officier B01"):
            idle = "WaitingAlerted" if bank.startswith("Off") else "WaitingUpright"
            self.assertEqual(neighbors("TransitionWaitingAlertedLeaningOut", names, bank), (idle, "LeaningOut"))
            self.assertEqual(neighbors("TransitionLeaningOutWaitingAlerted", names, bank), ("LeaningOut", idle))

    def test_lean_needs_the_right_hand_on_the_visible_pole(self):
        from pixel_guard import LEAN_KEYS, halberd_lean

        for action, n in LEAN_KEYS.items():
            active = np.ones(n, bool)
            gaps = np.tile([0.5, 20.0], (n, 1))
            self.assertTrue(halberd_lean(action, active, gaps))
            self.assertFalse(halberd_lean(action, active[:-1], gaps[:-1]))
            for gap in ([3, 20], [1, 2], [1, 30]):
                wrong = gaps.copy()
                wrong[1] = gap
                self.assertFalse(halberd_lean(action, active, wrong))
            active[0] = False
            self.assertFalse(halberd_lean(action, active, gaps))

    def test_halberd_fall_preserves_a_free_left_hand(self):
        visible = np.ones(7, bool)
        ends = np.zeros((7, 2, 3))
        start = np.arange(6)

        def contact(left, right=1.0):
            gaps = np.tile([1.0, 12.0], (7, 1))
            gaps[3] = right, left
            return visible, gaps, ~visible, ends

        for action in ("FallingBackUpright", "FallingBackSword"):
            def check(before, after, action=action):
                return _contact(
                    "Guard A04", "Pole", before, after, start, start + 1,
                    np.ones(6), action=action,
                )

            self.assertIsNone(check(contact(5.7), contact(10)))
            self.assertIsNotNone(check(contact(10), contact(1)))
            self.assertIsNotNone(check(contact(10), contact(10, 3)))
            self.assertIsNotNone(check(contact(5.7), contact(10, 3)))

    def test_release_requires_all_left_grips_and_exact_regrip_time(self):
        from pixel_guard import SPEAR_RELEASES, spear_release

        for action, (n, start, end) in SPEAR_RELEASES.items():
            active = np.ones(n, bool)
            gaps = np.ones((n, 2))
            gaps[start:end, 0] = 8
            self.assertTrue(spear_release(action, active, gaps))
            for k in range(n):
                broken = gaps.copy()
                broken[k, 1] = 3
                self.assertFalse(spear_release(action, active, broken))
                broken = gaps.copy()
                broken[k, 0] = 1 if start <= k < end else 8
                self.assertFalse(spear_release(action, active, broken))

    def test_spear_turn_compares_speed_at_the_same_end(self):
        from pixel_guard import HALBERD_SWING, HIT_SWING, LADDER_ENTRY

        for action, trace, count, reverse in (
            ("Hitting", HIT_SWING, 7, slice(2, None)),
            ("Hitting", HALBERD_SWING, 7, slice(2, None)),
            ("TransitionWaitingUprightClimbingLadderDownAlerted", LADDER_ENTRY, 9, slice(1, 3)),
        ):
            tips = np.zeros((count, 2, 3))
            tips[:len(trace)] = trace
            earlier = tips.copy()
            earlier[reverse] = tips[reverse, ::-1]
            live = np.ones(count, bool)
            gap = np.ones((count, 2))
            if count == 9:
                gap[1:, 0] = 10
            old = (live, gap, ~live, earlier)
            new = (live, gap, ~live, tips)
            start = np.arange(count - 1)

            def check(before, after):
                return _contact(
                    "Guard A04" if trace is HALBERD_SWING else "Guard B04",
                    "Pole", before, after, start, start + 1,
                    np.full(count - 1, 2), action=action,
                )

            self.assertIsNone(check(old, new))
            self.assertTrue(check(new, old))
            bad = tips.copy()
            bad[2] += 60
            self.assertTrue(check(old, (live, gap, ~live, bad)))

    def test_sweep_checks_the_material_end_of_the_shaft(self):
        from guard_sweep import verify_sweep

        tips = np.zeros((9, 2, 3))
        tips[6:, 1] = [[29, 46, -36], [57, 32, -7], [53, 26, 29]]
        verify_sweep(tips)
        for k in (6, 7, 8):
            bad = tips.copy()
            bad[k] = bad[k, ::-1].copy()
            with self.assertRaises(ValueError):
                verify_sweep(bad)

    def test_elbow_swivel_and_roll_keep_the_palm_fixed(self):
        from scipy.spatial.transform import Rotation
        from arm_swivel import adjust

        arm, fore = np.eye(3)[:2]
        rotations = Rotation.random(6, random_state=10)
        q, r, s = rotations[:2], rotations[2:4], rotations[4:]
        palm = 9 * q.apply(arm) + 12 * (q * r).apply(fore)
        swivel = palm / np.linalg.norm(palm, axis=1, keepdims=True)
        a, b, _ = adjust(
            (q, r, s), arm, fore, swivel, np.array([0.3, -0.5, 0.4, 0.7, 0.1, -0.3])
        )
        np.testing.assert_allclose(9 * a.apply(arm) + 12 * (a * b).apply(fore), palm)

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
