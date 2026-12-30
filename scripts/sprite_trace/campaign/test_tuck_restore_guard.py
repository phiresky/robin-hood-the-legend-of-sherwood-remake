"""Regressions for Tuck’s combat stance, get-up, and interpolated contact checks."""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import torch
from scipy.spatial.transform import Rotation

import tuck_restore_contacts as contact
import tuck_restore_guard as guard
from tuck_restore_clearance import planes


class GuardTests(unittest.TestCase):
    def test_reverse_poses_use_identical_skin_centers(self):
        for a, b in (
            ("WalkingSword", "WalkingBackwardsSword"),
            ("StrafingRightSword", "StrafingLeftSword"),
            (
                "TransitionWaitingSwordParryingSword",
                "TransitionParryingSwordWaitingSword",
            ),
        ):
            self.assertEqual(guard.FREE[a], guard.FREE[b][::-1])
        self.assertEqual(guard.FREE["StandingUpSword"][-1], guard.READY)
        self.assertEqual(
            guard.FREE["ParryingSword"],
            guard.FREE["TransitionParryingSwordWaitingSword"][:1],
        )

    def test_windows_include_adjacent_arcs_and_respect_loop(self):
        anchors, live = contact.windows(5, [0], False)
        np.testing.assert_array_equal(anchors, [1, 1, 0, 0, 0])
        np.testing.assert_array_equal(live, [1, 1, 0, 0, 0])
        anchors, live = contact.windows(5, [4], True)
        np.testing.assert_array_equal(anchors, [1, 0, 0, 0, 1])
        np.testing.assert_array_equal(live, [1, 0, 0, 1, 1])
        for bad in ([], [-1], [4], [5]):
            with self.assertRaises(ValueError):
                contact.windows(5, bad, False)

    @patch("tuck_restore_contacts.px", return_value=1)
    def test_local_rotation_uses_the_short_arc_with_a_moving_shoulder(self, _):
        names = {
            "Right" + name: i
            for i, name in enumerate(("Shoulder", "Arm", "ForeArm", "Hand"))
        }
        bind = np.tile(np.eye(4), (4, 1, 1))
        bind[:, 1, 3] = [0, 0, -1, -2]
        actor = SimpleNamespace(names=names, transforms=lambda: bind)
        w = np.tile(bind, (4, 1, 1, 1))
        w[:, 1, 0, 3] = np.arange(4)
        angles = [[160], [180], [-160], [180]]
        turn = Rotation.from_euler("z", angles, degrees=True).as_matrix()
        w[:, 1:, :3, :3] = turn[:, None]
        pose = contact.arm_curves(
            actor, w, "Right", SimpleNamespace(extras={"loop": True}), 2
        )
        x = torch.zeros((2, 3, 3), dtype=torch.float64, requires_grad=True)
        upper, _, hand, wrist, *_ = pose(x)
        np.testing.assert_allclose(upper.detach(), turn, atol=1.0e-8)
        np.testing.assert_allclose(hand.detach(), turn, atol=1.0e-8)
        np.testing.assert_allclose(
            wrist.detach(), w[:, 1, :3, 3] + turn @ [0.0, -2.0, 0.0], atol=1.0e-8
        )
        wrist[:, 0].sum().backward()
        self.assertTrue(torch.isfinite(x.grad).all())
        self.assertGreater(torch.linalg.vector_norm(x.grad).item(), 0)

    def test_cuff_clearance_does_not_change_with_a_rigid_arm_turn(self):
        robe = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 0)])
        tip = np.array([[-0.1, -0.1, 0.07], [0.1, 0.1, 0.09]])
        rot = contact.tensor(Rotation.from_euler("x", [[73]], degrees=True).as_matrix())
        item = contact.obstacle(robe, tip, np.zeros(3), np.eye(3), 0, planes(), 0.17)
        sample = contact.pack([item])
        gap = contact.deficit(
            (rot, rot, rot, contact.tensor([[0, 0, 10]])), sample, True
        )
        self.assertAlmostEqual(gap.item(), 0.10, places=8)
        self.assertIsNone(
            contact.obstacle(robe, tip + 20, np.zeros(3), np.eye(3), 0, planes(), 0.17)
        )

    @patch("tuck_restore_posture.px", return_value=29.0)
    def test_armed_get_up_preserves_the_fall_and_levels_the_neck(self, _):
        names = {
            k: i
            for i, k in enumerate(("Spine", "neck", "Head", "head_end", "headfront"))
        }
        bind = np.tile(np.eye(4), (5, 1, 1))
        actor = SimpleNamespace(names=names, transforms=lambda: bind)
        w = np.tile(bind, (16, 1, 1, 1))
        w[:8, 1:, :3, :3] = Rotation.from_euler("x", -75, degrees=True).as_matrix()
        w[8:, 1:, :3, :3] = Rotation.from_euler("x", -22, degrees=True).as_matrix()
        poses = guard.stand(
            actor, w, {"StandingUpSword": slice(0, 8), "StandingUp": slice(8, 16)}
        )
        np.testing.assert_array_equal(poses[:3], w[:3])
        np.testing.assert_array_equal(poses[8:], w[8:])
        np.testing.assert_array_equal(poses[:, 0], w[:, 0])
        pitch = np.degrees(np.arcsin(poses[3:8, names["Head"], 1, 2]))
        np.testing.assert_allclose(pitch, 8.5, atol=1.0e-8)

    def test_in_place_and_nonpositive_sample_counts_rejected(self):
        p = Path("Friar Tuck.glb")
        with self.assertRaisesRegex(ValueError, "separate"):
            guard.build(p, p)
        with self.assertRaisesRegex(ValueError, "positive"):
            guard.build(p, Path("test") / p, 0)


if __name__ == "__main__":
    unittest.main()
