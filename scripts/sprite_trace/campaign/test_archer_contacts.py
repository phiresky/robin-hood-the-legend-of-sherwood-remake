import unittest
from types import SimpleNamespace

import numpy as np

from archer_clearance import detour, extraction_gap, fitted_pull
from archer_contacts import (
    LOAD,
    LOOK_BOW,
    LOOK_HANDS,
    LOOK_IN,
    LOOK_OUT,
    SHOT,
    SOURCES,
    START,
    UNLOAD,
    arrow_rest,
    contacts,
    lookout_contacts,
    offset,
    palm_positions,
    running_contacts,
)
from archer_grip import check_grip
from archer_playback import delay_recoil
from stock_playback import bottle_contact, check_bottle


class ArcherContacts(unittest.TestCase):
    def test_marker_only_follows_closed_hand(self):
        names = {"LeftHand": 0, "LeftForeArm": 1, "LeftGrasp": 2, "LeftCurl1": 3}
        w = np.tile(np.eye(4), (2, 4, 1, 1))
        w[:, 0, 0, 3] = 1
        w[:, 2, 0, 3] = 1.08
        w[1, 3, :2, :2] = [[0, -1], [1, 0]]
        palms = palm_positions(w, names, "Left")
        np.testing.assert_allclose(palms[:, 0], [1.05, 1.08])
        np.testing.assert_allclose(palm_positions(w[1], names, "Left"), palms[1])

    def test_nock_moves_continuously_as_the_hand_opens(self):
        names = {"RightHand": 0, "RightForeArm": 1, "RightGrasp": 2, "RightCurl1": 3}
        w = np.tile(np.eye(4), (65, 4, 1, 1))
        w[:, 0, 0, 3] = 1
        w[:, 2, 0, 3] = 1.15
        t = np.deg2rad(np.linspace(67, 0, len(w)))
        w[:, 3, 0, 0] = w[:, 3, 1, 1] = np.cos(t)
        w[:, 3, 0, 1] = -np.sin(t)
        w[:, 3, 1, 0] = np.sin(t)
        x = palm_positions(w, names, "Right", opening=True)[:, 0]
        np.testing.assert_allclose(x[[0, -1]], [1.15, 1.05])
        self.assertLess(np.abs(np.diff(x)).max(), 0.004)

    def test_arrow_clears_the_glove_before_settling(self):
        names = {"LeftCurl1": 0}
        rest = arrow_rest(SHOT, 0, names)
        self.assertTrue(np.all(rest[:2] > 0))
        self.assertTrue(np.all(arrow_rest(LOAD, 3, names)[:2] > rest[:2]))
        np.testing.assert_allclose(
            arrow_rest(LOAD, 3.75, names), arrow_rest(UNLOAD, 0.25, names)
        )
        np.testing.assert_allclose(arrow_rest(LOAD, 4, names), rest)
        np.testing.assert_allclose(arrow_rest(SHOT, 0, {}), np.zeros(3))

    def test_leaning_recoil_leaves_projectile_and_keys_alone(self):
        shaft = np.arange(15, dtype=float).reshape(5, 3)
        body = shaft.copy()
        q = np.tile([0.0, 0.0, 0.0, 1.0], (5, 1))
        q[4] = [0, 0, 1, 0]
        delay_recoil(
            {
                ("Arrow", "translation"): shaft,
                ("Hips", "translation"): body,
                ("LeftArm", "rotation"): q,
            },
            4,
        )
        np.testing.assert_allclose(shaft.ravel(), np.arange(15))
        np.testing.assert_allclose(body[[0, 4]], shaft[[0, 4]])
        self.assertLess(body[2, 0], shaft[2, 0])
        np.testing.assert_allclose(np.linalg.norm(q, axis=1), 1)
        self.assertGreater(q[2, 2], 0)
        np.testing.assert_allclose(q[4], [0, 0, 1, 0])

    def test_arrow_hold_uses_palm_and_normalized_shaft(self):
        a = SimpleNamespace(
            names={"ExtractionArrow": 0, "RightForeArm": 1, "RightHand": 2}
        )
        w = np.tile(np.eye(4), (3, 3, 1, 1))
        w[:, 2, 0, 3] = 1
        w[:, 0, 1, 1] = 1.25
        w[:, 0, :3, 3] = [1.05, 0.25, 0]
        c = SimpleNamespace(name="ExtractingArrowSword")
        np.testing.assert_allclose(extraction_gap(a, w, 28), 0, atol=1e-8)
        self.assertTrue(fitted_pull(c, a, w, 28, np.arange(3)))
        w[1, 0, 0, 3] += 0.1
        self.assertFalse(fitted_pull(c, a, w, 28, np.arange(3)))

    def test_curled_extraction_hand_must_be_on_the_shaft(self):
        a = SimpleNamespace(
            names={
                "ExtractionArrow": 0,
                "RightForeArm": 1,
                "RightHand": 2,
                "RightGrasp": 3,
                "RightCurl1": 4,
            }
        )
        c = SimpleNamespace(name="ExtractingArrowBow")
        w = np.tile(np.eye(4), (3, 5, 1, 1))
        w[:, 4, :2, :2] = [[0, -1], [1, 0]]
        w[:, 0, 1, 3] = 0.25
        self.assertTrue(fitted_pull(c, a, w, 28, np.arange(3)))
        w[1, 3, 2, 3] = 0.02
        with self.assertRaisesRegex(ValueError, "missed extraction grip"):
            fitted_pull(c, a, w, 28, np.arange(3))

    def test_pickup_requires_visible_bottle_at_right_palm(self):
        a = SimpleNamespace(names={"RightForeArm": 0, "RightHand": 1})
        c = SimpleNamespace(extras={"actionDone": 3})
        w = np.tile(np.eye(4), (10, 2, 1, 1))
        w[:, 1, 2, 3] = 0.6
        tr = {
            ("Ale bottle", "scale"): np.zeros((10, 3)),
            ("Ale bottle", "translation"): bottle_contact(a, w, "RightHand"),
        }
        tr["Ale bottle", "scale"][3:] = 1

        def verify():
            check_bottle(a, c, np.arange(10), tr, w, 1, 32, "RightHand")

        verify()
        tr["Ale bottle", "scale"][2] = 1
        with self.assertRaisesRegex(ValueError, "visibility"):
            verify()
        tr["Ale bottle", "scale"][2] = 0
        tr["Ale bottle", "translation"][7, 2] = 0.6
        with self.assertRaisesRegex(ValueError, "palm"):
            verify()

    def setUp(self):
        names = (
            "LeftHand",
            "LeftForeArm",
            "RightHand",
            "RightForeArm",
            "Bow",
            "Upper string",
            "Lower string",
            "Arrow",
        )
        self.ids = {name: i for i, name in enumerate(names)}
        self.w = np.tile(np.eye(4), (4, len(names), 1, 1))
        self.w[:, 0, 0, 3] = -0.05
        self.w[:, 1, 0, 3] = -0.25
        self.w[:, 2, 2, 3] = -0.75
        self.w[:, 3, 2, 3] = -0.95
        self.w[:, 7, 2, 3] = -0.70
        self.w[0, 7, :3, :3] = [[1, 0, 0], [0, 0, -1], [0, 0.815 / 1.841, 0]]
        self.w[1:, 7, :3, :3] = 0
        rest = -0.129 * 1.78
        for i, sign in ((5, 1), (6, -1)):
            self.w[:, i, 1, 3] = sign * 0.356 * 1.78
            self.w[:, i, 2, 3] = rest
            self.w[:, i, 1, 1] = -sign * 0.356
            self.w[0, i, 2, 1] = (-0.70 - rest) / 1.78

    def reason(self):
        return contacts(SHOT, 1, self.w, self.ids, 32)

    def test_release(self):
        self.assertIsNone(self.reason())
        self.assertIsNotNone(contacts(SHOT, 2, self.w, self.ids, 32))
        self.w[1, 7] = self.w[0, 7]
        self.assertIn("visibility", self.reason())

    def test_string_and_grip(self):
        self.w[2, 5, 1, 1] *= 0.95
        self.assertIn("nock", self.reason())
        self.w[2, 5, 1, 3] += 0.02
        self.assertIn("tip", self.reason())
        self.w[0, 0, 0, 3] += 0.1
        self.assertIn("palm", self.reason())

    def test_arrow_direction(self):
        self.w[0, 7, 2, 1] *= -1
        self.assertIn("rest", self.reason())

    def test_draw_hand(self):
        self.w[0, 2, 2, 3] -= 0.04
        self.assertIn("draw hand", self.reason())

    def test_matching_sprites_share_sources(self):
        self.assertEqual(SOURCES[UNLOAD], [SOURCES[LOAD][k] for k in (6, 3, 2, 1, 0)])
        for suffix in ("", "Up", "LeaningOut"):
            self.assertEqual(
                SOURCES["AimingWithBow" + suffix], SOURCES[SHOT + suffix][:1]
            )

    def test_slide_along_limb_before_running(self):
        w = self.w[1:].copy()
        for i, d in enumerate((11, -6, 0)):
            w[i, :2, :3, 3] += offset(d) / 32
        self.assertIsNone(running_contacts(START, w, self.ids, 32))
        w[0, 0, :3, 3] -= offset(11) / 32
        self.assertIn("slipped", running_contacts(START, w, self.ids, 32))

    def test_running_requires_relaxed_string_and_empty_bow(self):
        w = self.w[1:].copy()
        for i, d in enumerate((11, -6, 0)):
            w[i, :2, :3, 3] += offset(d) / 32
        w[0, 6, 0, 3] += 0.03
        self.assertIn("tip", running_contacts(START, w, self.ids, 32))
        w[0, 7] = self.w[0, 7]
        self.assertIn("arrow", running_contacts(START, w, self.ids, 32))

    def test_detour_stays_on_one_side_when_shortest_direction_switches(self):
        candidates = [
            np.array([[0.9, 0, 0], [-1.0, 0, 0]]),
            np.array([[1.0, 0, 0], [-0.9, 0, 0]]),
        ]
        x = detour(candidates)[:, 0]
        self.assertGreater(x[0] * x[1], 0)

    def test_clear_interval_keeps_existing_pose(self):
        path = detour([np.array([[0.1, 0, 0], [0, 0, 0]])] * 5)
        np.testing.assert_array_equal(path, np.zeros((5, 3)))

    def test_lookout_stows_bow_and_shades_eyes(self):
        w = self.w.copy()
        w[:, 7, :3, :3] = 0
        for k, (p, z, y) in enumerate(LOOK_BOW[:4]):
            y = y / np.linalg.norm(y)
            z = z - y * (z @ y)
            z = z / np.linalg.norm(z)
            w[k, 4, :3, 3] = p / 32
            w[k, 4, :3, :3] = np.column_stack((np.cross(y, z), y, z))
            for j, side in enumerate(("Right", "Left")):
                for part, length in (("Hand", 0.05), ("ForeArm", 0.25)):
                    w[k, self.ids[side + part], :3, 3] = LOOK_HANDS[k, j] / 32 - [
                        0,
                        0,
                        length,
                    ]
            for i, sign in ((5, 1), (6, -1)):
                w[k, i, :3, 3] = p / 32 - 0.129 * 1.78 * z + sign * 0.356 * 1.78 * y
                w[k, i, :3, 1] = -sign * 0.356 * y
        self.assertIsNone(lookout_contacts(LOOK_IN, w, self.ids, 32))
        self.assertIsNone(lookout_contacts(LOOK_OUT, w[::-1], self.ids, 32))
        w[3, 0, :3, 3] = w[3, 4, :3, 3]
        self.assertIn("hand", lookout_contacts(LOOK_IN, w, self.ids, 32))
        w[2, 4, 0, 3] += 0.2
        self.assertIn("carry", lookout_contacts(LOOK_IN, w, self.ids, 32))

    def test_intermediate_grip_loss_and_release(self):
        w = self.w[:3].copy()
        idx = np.array([0, 1])
        w[:, 2, 2, 3] = 2
        w[:, 3, 2, 3] = 1.8
        w[:, 0, :3, 3] += offset(14) / 32
        w[:, 1, :3, 3] += offset(14) / 32
        # The hand is exactly on the upper limb at both native keys.
        self.assertAlmostEqual(next(check_grip(w, self.ids, 32, idx, 2))[2], 0)
        w[1, 0:2, 0, 3] += 0.25
        self.assertAlmostEqual(next(check_grip(w, self.ids, 32, idx, 2))[2], 8)
        w[2, 0:2, 0, 3] += 0.25
        self.assertFalse(list(check_grip(w, self.ids, 32, idx, 2)))
        w[2, 0:2, 0, 3] -= 0.25
        w[2, 4, :3, :3] = 0
        self.assertFalse(list(check_grip(w, self.ids, 32, idx, 2)))
