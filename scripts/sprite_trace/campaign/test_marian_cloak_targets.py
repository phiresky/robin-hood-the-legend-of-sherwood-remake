"""Exercise the optional multiview pose corrections without game data."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import marian_cloak_playback as play
import marian_cloak_targets as poses
import numpy as np
from marian_cloak_hands import BOW_BRACE, BOW_LIMB
from scipy.spatial.transform import Rotation


class References(unittest.TestCase):
    def test_foreground_and_anchor_match(self):
        mask = np.array([[False, True], [True, False]])
        rgb = np.arange(12, dtype=np.uint8).reshape((2, 2, 3))
        image = (rgb, mask, -6, 9)
        other = rgb.copy()
        other[~mask] = 17
        self.assertTrue(poses.same(image, (other, mask, -6, 9)))
        self.assertFalse(poses.same(image, (other, mask, -5, 9)))
        self.assertFalse(poses.same(image, (other, ~mask, -6, 9)))
        other[mask] = 17
        self.assertFalse(poses.same(image, (other, mask, -6, 9)))

    def test_reject_one_changed_facing(self):
        source = SimpleNamespace(nodes=[])
        doc = {
            "animations": [
                {"name": name, "extras": {"actionId": i}, "channels": []}
                for i, name in enumerate(("sword", "sparring"))
            ]
        }

        def view(bank, action, facing, key):
            image = np.zeros((1, 1, 3))
            return image, np.ones((1, 1), bool), int(facing == 15 and action == 1), 0

        with patch.object(
            poses, "MATCHES", {"sword": {0: ("sparring", 0)}}
        ), patch.object(poses, "STANCE", {}), patch.object(
            poses, "_reference", side_effect=view
        ) as ref:
            with self.assertRaisesRegex(ValueError, "differs"):
                poses.prepare(source, doc)
            self.assertEqual(ref.call_count, 32)

    def test_standing_bow_keeps_both_tip_anchors(self):
        # The source rig uses nonuniform scale, so a scalar length ratio
        # would detach the string even if the pose matched in all views.
        actor = SimpleNamespace(names={"LeftHand": 0})
        scale = np.array([1.0, 1.0, 0.75])
        axis = Rotation.from_rotvec([0.4, -0.17, 0.73])
        center = np.array([0.1, 0.2, 0.3])
        tr = {
            ("Bow", "rotation"): np.array([[0.0, 0.0, 0.0, 1.0]]),
            ("Bow", "translation"): np.zeros((1, 3)),
        }
        for name in ("Bow", "Top string", "Bottom string"):
            tr[name, "scale"] = (
                scale[None, :].copy()
                if name == "Bow"
                else np.array([[0.68, 0.34, 0.68]])
            )
            tr[name, "translation"] = np.zeros((1, 3))
        donor = {key: v[0] * 0.8 for key, v in tr.items()}
        donor["Bow", "rotation"] = axis.as_quat()
        donor["Bow", "translation"] = center
        donors = {poses.RISE: {0: donor}}
        world = np.tile(np.eye(4), (1, 1, 1, 1))
        with patch.object(
            poses, "MATCHES", {poses.RISE: {0: ("draw", 0)}}
        ), patch.object(poses, "STANCE", {poses.RISE: {}}), patch.object(
            poses, "SHIFTS", {}
        ), patch.object(
            poses, "support"
        ), patch.object(
            poses, "world_matrices", return_value=world
        ):
            poses.apply(actor, poses.RISE, tr, lambda *args: None, donors)
        for part, sign in [("Top string", 1), ("Bottom string", -1)]:
            p = center + axis.apply(scale * [0, sign * BOW_LIMB, BOW_BRACE])
            np.testing.assert_allclose(tr[part, "translation"][0], p)
        np.testing.assert_array_equal(tr["Bow", "scale"][0], scale)


class BowClearance(unittest.TestCase):
    def test_roll_carries_the_string_and_preserves_the_grip(self):
        for label, angles in poses.ROLL.items():
            n = len(angles) + 1
            q = Rotation.from_rotvec([0.25, -0.2, 0.35])
            p = np.array([0.2, 0.6, 0.7])
            original = {
                ("Bow", "translation"): np.tile(p, (n, 1)),
                ("Bow", "rotation"): np.tile(q.as_quat(), (n, 1)),
            }
            for part, side in [("Top string", 1), ("Bottom string", -1)]:
                tip = p + q.apply([0, side * BOW_LIMB, BOW_BRACE])
                original[part, "translation"] = np.tile(tip, (n, 1))
                original[part, "rotation"] = np.tile(q.as_quat(), (n, 1))
            output = {k: v.copy() for k, v in original.items()}
            poses.turn_bow(label, original, output.__getitem__)
            rot = Rotation.from_quat(output["Bow", "rotation"])
            np.testing.assert_array_equal(
                output["Bow", "translation"], original["Bow", "translation"]
            )
            np.testing.assert_allclose(
                rot.apply([0, 1, 0]), np.tile(q.apply([0, 1, 0]), (n, 1))
            )
            for part, side in [("Top string", 1), ("Bottom string", -1)]:
                expected = p + rot.apply([0, side * BOW_LIMB, BOW_BRACE])
                np.testing.assert_allclose(output[part, "translation"], expected)
            for i, angle in enumerate(angles):
                if not angle:
                    for key, v in output.items():
                        np.testing.assert_array_equal(v[i], original[key][i])

    def test_intermediate_turns_keep_original_samples_exact(self):
        for label in play.ROLL_PATH:
            n = 4 * len(poses.ROLL[label]) + 1
            q = np.tile([0.0, 0.0, 0.0, 1.0], (n, 1))
            p = np.tile([0.2, 0.6, 0.7], (n, 1))
            t = {("Bow", "translation"): p.copy(), ("Bow", "rotation"): q.copy()}
            for part, side in [("Top string", 1), ("Bottom string", -1)]:
                t[part, "translation"] = p + [0, side * BOW_LIMB, BOW_BRACE]
                t[part, "rotation"] = q.copy()
            original = {k: v[::4].copy() for k, v in t.items()}
            play.turn_between(label, t)
            for k, v in original.items():
                np.testing.assert_array_equal(t[k][::4], v)
            rot = Rotation.from_quat(t["Bow", "rotation"])
            for part, side in [("Top string", 1), ("Bottom string", -1)]:
                np.testing.assert_allclose(
                    t[part, "translation"],
                    p + rot.apply([0, side * BOW_LIMB, BOW_BRACE]),
                )

    def test_refuse_mismatched_timing(self):
        values = {("Bow", "rotation"): np.array([[0, 0, 0, 1]])}
        with self.assertRaises(ValueError):
            poses.turn_bow("DyingBow", values, values.__getitem__)


class Plant(unittest.TestCase):
    def test_reach_preserves_limb_lengths_and_orientation(self):
        start = np.array([0.0, 0.9, 0.0])
        knee = np.array([0.0, 0.5, 0.1])
        foot = np.array([0.0, 0.1, 0.0])
        for distance in (0.48, 2.0):
            goal = np.array([0.05, 0.9 - distance, 0.03])
            R, S, d = poses.brace(start, knee, foot, goal)
            bent = start + R @ (knee - start)
            end = bent + S @ (foot - knee)
            np.testing.assert_allclose(end, foot + d, atol=1.0e-10)
            self.assertAlmostEqual(np.linalg.det(R), 1)
            self.assertAlmostEqual(np.linalg.det(S), 1)
            if distance < 1:
                np.testing.assert_allclose(end, goal)
            else:
                self.assertLess(
                    np.linalg.norm(end - start), 2 * np.linalg.norm(knee - start)
                )

    def test_straight_knee_and_degenerate_bones(self):
        a, b, c = np.eye(3)[1], 0.5 * np.eye(3)[1], np.zeros(3)
        goal = np.array([0.1, 0.1, 0.1])
        R, S, d = poses.brace(a, b, c, goal)
        np.testing.assert_allclose(a + R @ (b - a) + S @ (c - b), c + d)
        with self.assertRaises(ValueError):
            poses.brace(a, a, c, goal)


if __name__ == "__main__":
    unittest.main()
