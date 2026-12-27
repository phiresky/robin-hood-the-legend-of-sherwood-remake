"""Crossbow path, grip, and assembly regression tests."""

import unittest
from itertools import pairwise
from types import SimpleNamespace
from unittest.mock import patch

import crossbow_recovery as recovery
import numpy as np
from scipy.spatial.transform import Rotation


class TestCrossbowRecovery(unittest.TestCase):
    def test_selects_only_crossbowman_poses(self):
        for i in range(6):
            actions = recovery.targets(f"Crossbowman0{i}")
            self.assertIn("WaitingUpright", actions)
            self.assertIn("WalkingAlerted", actions)
            self.assertNotIn("ShootingWithBow", actions)
            self.assertNotIn("BeingUnconscious", actions)
        for bank in ("Archer00", "RobinTown", "Crossbowman00-changed"):
            self.assertFalse(recovery.targets(bank))

    def test_clip_length_validated_before_writes(self):
        clip = SimpleNamespace(name="Rolling", extras={"frames": [None] * 3})
        tracks = {}
        with self.assertRaisesRegex(ValueError, "requires 4 poses"):
            recovery.hook("Crossbowman00", clip, None, tracks, {})
        self.assertFalse(tracks)

    def test_two_sided_limbs_do_not_flip_between_keys(self):
        for name, (_, path) in recovery._PATHS.items():
            axes = np.stack([recovery._pose(i)[1] for i in path])
            np.testing.assert_allclose(np.linalg.det(axes), 1, atol=1e-8)
            for before, after in pairwise(axes):
                self.assertGreater(np.trace(before.T @ after), 1, name)

    def test_reversed_paths_and_held_endpoints(self):
        paths = {name: ids for name, (_, ids) in recovery._PATHS.items()}
        for suffix in ("", "Alerted"):
            self.assertEqual(
                paths["ClimbingLadderUp" + suffix],
                paths["ClimbingLadderDown" + suffix][::-1],
            )
        self.assertEqual(
            paths["BeingLiftedLittleJohn"], paths["BeingDroppedLittleJohn"][::-1]
        )
        self.assertEqual(
            paths["BeingLiftedLittleJohn"][-1:], paths["BeingCarriedLittleJohn"]
        )
        self.assertEqual(paths["DyingUpright"][-1:], paths["BeingDead"])

    def test_only_armed_hand_tracks_stock_on_ladder(self):
        self.assertEqual(
            set(recovery._grips("ClimbingLadderUp", "climb", 1, False)), {"Right"}
        )
        self.assertEqual(
            set(recovery._grips("WalkingUpright", "walk", 1, False)), {"Right", "Left"}
        )
        self.assertFalse(recovery._grips("DyingUpright", "die", 7, False))

    def test_missing_lift_tracks_are_rebuilt_with_attached_strings(self):
        clip = SimpleNamespace(
            name="BeingLiftedLittleJohn", extras={"frames": [None] * 5}
        )
        actor = SimpleNamespace(
            v=np.array([[0, 0, 0], [0, 1.76, 0]]), transforms=lambda *args: None
        )
        tracks = {}
        with (
            patch.object(
                recovery, "_grasp", side_effect=lambda actor, world, side, point: point
            ),
            patch.object(recovery, "_fit_arm") as fit,
        ):
            recovery.hook("Crossbowman00", clip, actor, tracks, {})
        self.assertEqual(fit.call_count, 10)
        for i in range(5):
            base = tracks["Crossbow", "translation"][i]
            r = Rotation.from_quat(tracks["Crossbow", "rotation"][i])
            scale = tracks["Crossbow", "scale"][i]
            self.assertTrue(np.all(scale > 0))
            for hand, sign in (("Left", 1), ("Right", -1)):
                tip = tracks[f"{hand} crossbow string", "translation"][i]
                local = r.inv().apply(tip - base) / scale
                np.testing.assert_allclose(
                    local, [sign * 0.47872, 0, 0.28512], atol=1e-8
                )
            self.assertFalse(tracks["Crossbow bolt", "scale"][i].any())


if __name__ == "__main__":
    unittest.main()
