"""Exact sprite correspondence and gesture safety tests."""

import unittest

import numpy as np

from pixel_guard import ALERT_RELEASES, alert_contacts
from pose_matches import nearby, signature, visible_tracks
from stock_alert import ACTIONS, TARGETS


class PoseTests(unittest.TestCase):
    def test_all_facings_and_offsets(self):
        directions = [[[0, 1, "png"]] for _ in range(16)]
        expected = signature(directions, 0)
        for column, change in enumerate([2, 3, "other"]):
            adjusted = [[[*row[0]]] for row in directions]
            adjusted[15][0][column] = change
            self.assertNotEqual(signature(adjusted, 0), expected)

    def test_hidden_props(self):
        channels = {
            ("bolt", "scale"): np.array([[0, 0, 0], [1, 1, 1]]),
            ("bolt", "translation"): np.ones((2, 3)),
            ("arm", "rotation"): np.ones((2, 4)),
        }
        self.assertEqual(visible_tracks(channels, 0, {"bolt"}), {("arm", "rotation")})
        self.assertEqual(visible_tracks(channels, 1, {"bolt"}), channels.keys())

    def test_equivalent_quaternions_and_limb_distance(self):
        tr = {
            ("arm", "rotation"): np.array([[1, 0, 0, 0], [-1, 0, 0, 0], [0, 0, 1, 0]])
        }
        self.assertTrue(nearby(tr, tr, 0, tr, 1, np.zeros((2, 3))))
        self.assertFalse(nearby(tr, tr, 0, tr, 2, np.zeros((2, 3))))
        self.assertFalse(nearby(tr, tr, 0, tr, 1, np.full((2, 3), 2)))

    def test_right_hand_release(self):
        for action, keys in ACTIONS.items():
            minimum = ALERT_RELEASES[action]
            self.assertEqual([x > 0 for x in minimum], [i in TARGETS for i in keys])
            shown = np.ones(len(keys), bool)
            gaps = np.ones((len(keys), 2))
            gaps[:, 0] += minimum
            self.assertTrue(alert_contacts(action, shown, gaps))
            self.assertFalse(
                alert_contacts(action, shown, gaps[::-1])
                if action.endswith("WaitingAlerted")
                else alert_contacts(action, shown, np.ones_like(gaps))
            )
            gaps[2, 1] = 4
            self.assertFalse(alert_contacts(action, shown, gaps))

    def test_reverse_passenger_and_offsets(self):
        from spatial_lift import check_reverse

        original = [[[0, 0, "a"], [0, 1, "b"]] for _ in range(16)]
        drop = [list(reversed(d)) for d in original]
        self.assertTrue(check_reverse(drop, original, (1, 0)))
        self.assertFalse(check_reverse(drop, original, (0, 1)))
        self.assertFalse(check_reverse(drop[:-1], original, (1, 0)))
        drop[15][0] = [0, 2, "b"]
        self.assertFalse(check_reverse(drop, original, (1, 0)))

    def test_only_covered_pixels_change(self):
        from paired_depth import combine

        a = np.array([[[1, 2, 3, 255], [2, 4, 6, 255], [1, 1, 1, 255]]], "u1")
        b = np.array([[[3, 2, 1, 255], [4, 5, 6, 255], [0, 0, 0, 0]]], "u1")
        flat = combine(a, b)
        joint = combine(a, b, np.array([[True, False, False]]))
        np.testing.assert_array_equal(flat[0, 0], b[0, 0])
        np.testing.assert_array_equal(joint[0, 0], a[0, 0])
        np.testing.assert_array_equal(joint[0, 1], b[0, 1])
        np.testing.assert_array_equal(joint[0, 2], a[0, 2])

    def test_depth_cut_uses_quarter_turn_and_native_offsets(self):
        from paired_depth import SIDE, covered, cut

        painter = np.full((16, SIDE, SIDE), -1e20, "f")
        passenger = painter.copy()
        mid = SIDE // 2
        painter[3, mid - 1, mid - 1 : mid + 2] = [12, 11, 30]
        passenger[15, mid - 1, mid - 1 : mid + 1] = 6
        hidden = covered(painter, passenger, 6)
        self.assertEqual(hidden.sum(), 1)
        rgb = np.full((3, 4, 3), 200, "u1")
        mask = np.ones((3, 4), bool)
        result, show = cut(rgb, mask, -2, -2, hidden[15])
        self.assertTrue(mask.all())
        self.assertEqual(show.sum(), 11)
        self.assertFalse(show[1, 1])
        np.testing.assert_array_equal(result[1, 1], [0, 251, 0])
