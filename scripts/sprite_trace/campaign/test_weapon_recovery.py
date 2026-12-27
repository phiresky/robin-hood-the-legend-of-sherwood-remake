"""Trajectory and contact tests for the manually traced weapon corrections."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import weapon_recovery as recovery
from scipy.spatial.transform import Rotation


class TestWeaponRecovery(unittest.TestCase):
    def test_selects_only_relevant_actions(self):
        for slot in range(6):
            self.assertEqual(recovery.targets(f"Soldier B0{slot}"), {"Rolling"})
            self.assertIn(
                "ClimbingLadderUpAlerted", recovery.targets(f"Soldier A0{slot}")
            )
        self.assertFalse(recovery.targets("RobinHood"))
        self.assertFalse(recovery.targets("Guard A02"))
        self.assertFalse(recovery.targets("Knight03"))

    def test_sword_never_reverses_during_roll(self):
        for row in recovery._ROLL:
            q = Rotation.from_quat(recovery._direction(row[3:]))
            tip = q.apply([0, 1, 0])
            self.assertGreater(tip[0], 0.95)
            self.assertAlmostEqual(np.linalg.det(q.as_matrix()), 1)

    def test_keeps_both_grips_on_the_haft(self):
        for weapon, rows in [("Sword", recovery._ROLL), ("Pole", recovery._FORK)]:
            for row in rows:
                palms = {}

                def reach(side, target, *args, palms=palms):
                    palms[side] = target
                    return target

                tracks = {
                    (weapon, "translation"): np.zeros((1, 3)),
                    (weapon, "rotation"): np.zeros((1, 4)),
                }
                with patch.object(recovery, "_reach", side_effect=reach):
                    recovery._held(tracks, 0, {}, 32, row[:3], row[3:], weapon)
                q = Rotation.from_quat(tracks[weapon, "rotation"][0])
                center = tracks[weapon, "translation"][0]
                left, right = [
                    q.inv().apply(palms[s] - center) * 32 for s in ("Left", "Right")
                ]
                np.testing.assert_allclose([left[[0, 2]], right[[0, 2]]], 0, atol=1e-8)
                self.assertGreater(left[1] - right[1], 3)
                self.assertLess(left[1], 18)
                self.assertGreater(right[1], -6)

    def test_mismatched_motion_is_rejected_before_touching_tracks(self):
        clip = SimpleNamespace(name="Rolling", extras={"frames": [None] * 3})
        with self.assertRaisesRegex(ValueError, "requires 4 poses"):
            recovery.hook("Soldier B00", clip, None, {}, {})

    def test_shield_handle_stays_at_palm(self):
        tracks = {
            ("Shield", kind): np.zeros((1, n))
            for kind, n in [("translation", 3), ("rotation", 4), ("scale", 3)]
        }
        pose = {name: np.eye(4) for name in ("LeftArm", "LeftForeArm", "LeftShoulder")}
        palm = np.array([0.3, 1.3, 0.32])
        with (
            patch.object(recovery, "_world", return_value=pose),
            patch.object(recovery, "_reach", return_value=palm),
        ):
            recovery._shield(None, tracks, 0, pose, 32, recovery._DOWN[6])
        rotation = Rotation.from_quat(tracks["Shield", "rotation"][0])
        grip = tracks["Shield", "translation"][0] + rotation.apply([0, 0.045, -0.041])
        np.testing.assert_allclose(grip, palm)
        np.testing.assert_array_equal(tracks["Shield", "scale"][0], [1, 1, 1])

    def test_ladder_return_path(self):
        for mode in ("", "Alerted"):
            for direction in ("Up", "Down"):
                name = "ClimbingLadder" + direction + mode
                clip = SimpleNamespace(name=name, extras={"frames": [None] * 12})
                actor = SimpleNamespace(v=np.eye(3))
                with (
                    patch.object(recovery, "_world", return_value={}),
                    patch.object(recovery, "_shield") as shield,
                ):
                    recovery.hook("Soldier A00", clip, actor, {}, {})
                    poses = tuple(call.args[-1] for call in shield.call_args_list)
                    self.assertEqual(
                        poses,
                        recovery._DOWN if direction == "Down" else recovery._DOWN[::-1],
                    )
                    self.assertTrue(all(row[2] > 0 for row in poses))


if __name__ == "__main__":
    unittest.main()
