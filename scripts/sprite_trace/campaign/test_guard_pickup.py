import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from scipy.spatial.transform import Rotation

from guard_idle import apply_pose
from guard_pickup import relax
from guard_reach import seed
from halberd_playback import arrow_gap, bottle_hand, follow_arrow
from pixel_guard import GROUND_REACH, spear_reach
from stock_playback import check_bottle


class PickupTests(unittest.TestCase):
    def test_smooth_turn_with_quaternion_sign_change(self):
        angles = np.repeat([0, 165], 5)
        v = Rotation.from_euler("x", angles[:, None], degrees=True).as_quat()
        v[5:] *= -1
        relax(v)
        q = Rotation.from_quat(v)
        self.assertLess(np.degrees((q[4].inv() * q[5]).magnitude()), 90)
        np.testing.assert_allclose(
            q.as_euler("xyz", degrees=True)[[0, -1], 0], [0, 165]
        )

    def test_bottle_must_be_in_the_correct_hand_and_appear_on_event(self):
        a = SimpleNamespace(names={"RightGrasp": 0, "LeftGrasp": 1})
        c = SimpleNamespace(extras={"actionDone": 3})
        w = np.zeros((21, 2, 4, 4))
        w[:, 1, 0, 3] = 1
        tr = {
            ("Ale bottle", "scale"): np.zeros((21, 3)),
            ("Ale bottle", "translation"): np.zeros((21, 3)),
        }
        tr["Ale bottle", "scale"][6:] = 1

        def verify(family):
            check_bottle(
                a, c, np.arange(11), tr, w, 2, 24, bottle_hand(Path(family + ".glb"))
            )

        verify("Guard B")
        with self.assertRaisesRegex(ValueError, "palm"):
            verify("Guard A00")
        tr["Ale bottle", "translation"][:, 0] = 1
        verify("Guard A")
        tr["Ale bottle", "scale"][5] = 1
        with self.assertRaisesRegex(ValueError, "visibility"):
            verify("Guard A")

    def test_ground_reach_uses_right_grip_and_returns_on_cue(self):
        for name, path in GROUND_REACH.items():
            n = len(path)
            visible = np.ones(n, dtype=bool)
            gaps = np.column_stack(
                [np.zeros(n), np.array([0, 18, 27, 23, 17])[list(path)]]
            )
            self.assertTrue(spear_reach(name, visible, gaps))
            for k in range(n):
                visible[k] = False
                self.assertFalse(spear_reach(name, visible, gaps))
                visible[k] = True
                for j in (0, 1):
                    moved = gaps.copy()
                    moved[k, j] += 5
                    self.assertFalse(spear_reach(name, visible, moved))

    def test_ground_seed_switches_fingers(self):
        right = ("RightCurl1", "rotation")
        left = ("LeftCurl1", "rotation")
        path = GROUND_REACH["TakingNet"]
        tr = {left: np.ones((len(path) + 1, 4))}
        source = np.arange(16).reshape(4, 4)
        seed(tr, {right: source}, path)
        np.testing.assert_array_equal(tr[right][:-1], source[[0, 1, 2, 2, 3, 1, 1]])
        np.testing.assert_array_equal(
            tr[left], np.tile([0, 0, 0, 1], (len(path) + 1, 1))
        )

    def test_arrow_follows_a_moving_palm_between_keys(self):
        from unittest.mock import patch

        actor = SimpleNamespace(names={"LeftGrasp": 0})
        world = np.zeros((17, 1, 4, 4))
        palm = world[:, 0, :3, 3]
        palm[:, 0] = np.linspace(0, 0.5, len(palm)) ** 2
        tr = {
            ("ExtractionArrow", "translation"): np.zeros_like(palm),
            ("ExtractionArrow", "rotation"): Rotation.from_euler(
                "x", np.linspace(0, 90, len(palm))[:, None], degrees=True
            ).as_quat(),
            ("ExtractionArrow", "scale"): np.ones_like(palm),
        }
        with patch("halberd_playback.world_matrices", return_value=world):
            follow_arrow(actor, tr, 2, np.array([0.25, 0.3, 0.3]))
        error, dist, _ = arrow_gap(tr, palm, slice(6, 11))
        np.testing.assert_allclose(error, 0, atol=1e-8)
        np.testing.assert_allclose(dist, [0.25, 0.275, 0.3, 0.3, 0.3])
        np.testing.assert_array_equal(tr["ExtractionArrow", "translation"][[5, 11]], 0)
        tr["ExtractionArrow", "scale"][8] = 0
        self.assertAlmostEqual(arrow_gap(tr, palm, slice(8, 9))[0][0], 0.3)
        tr["ExtractionArrow", "translation"][:] = 0
        with patch("halberd_playback.world_matrices", return_value=world):
            follow_arrow(actor, tr, 2, np.array([0.1, 0.3, 0.3, 0.5]), start=5)
        error, dist, _ = arrow_gap(tr, palm, slice(10, 17))
        np.testing.assert_allclose(error, 0, atol=1e-8)
        np.testing.assert_allclose(dist, [0.1, 0.2, 0.3, 0.3, 0.3, 0.4, 0.5])
        np.testing.assert_array_equal(tr["ExtractionArrow", "translation"][:10], 0)

    def test_idle_only_resets_unused_fingers(self):
        finger = ("LeftCurl1", "rotation")
        prop = ("Roast", "scale")
        pole = ("Pole", "translation")
        tr = {finger: np.ones((2, 4)), prop: np.ones((2, 3)), pole: np.ones((2, 3))}
        apply_pose(tr, {pole: np.zeros((1, 3))}, 1, 0)
        np.testing.assert_array_equal(tr[finger][1], [0, 0, 0, 1])
        np.testing.assert_array_equal(tr[finger][0], 1)
        np.testing.assert_array_equal(tr[prop], 1)
        np.testing.assert_array_equal(tr[pole][1], 0)
