import unittest
from types import SimpleNamespace

import numpy as np
from guard_restore_clearance import cylinder, route
from guard_restore_hand import LAYOUTS
from guard_restore_release import close_arm, fractions, support_samples
from guard_restore_stop import (
    ALERT_WALK,
    ALERTED,
    ARM,
    UPRIGHT,
    WALK,
    native_times,
    stop,
)
from scipy.spatial.transform import Rotation


class GuardGestures(unittest.TestCase):
    def test_scaled_shaft_collar_and_tip(self):
        pole = np.tile(np.eye(4), (2, 1, 1))
        pole[1, :3, :3] *= 0.5
        pole[:, :3, 3] = [1, -1, 0]
        for bank, station, radii in (
            ("Guard A", [20.0, 22.5, 53.0, 54.0], [0.72, 2.8, 0.06, 0]),
            ("Guard B", [26.0, 26.79, 40.812, 41.0], [0.684, 1.026, 0.0114, 0]),
        ):
            with self.subTest(bank=bank):
                p = np.column_stack([np.ones(4), station, np.zeros(4)])
                pos = p[None] @ pole[:, :3, :3] + pole[:, None, :3, 3] * 32
                radial, radius = cylinder(pole, pos, 32, bank)
                np.testing.assert_allclose(radius[0], radii, atol=1e-8)
                np.testing.assert_allclose(
                    radius[1], np.asarray(radii) * 0.5, atol=1e-8
                )
                np.testing.assert_array_equal(radial[:, 0], [[1, 0, 0], [0.5, 0, 0]])

    def test_sweeping_wrist_takes_one_side_of_shaft(self):
        pole = np.tile(np.eye(4), (13, 1, 1))
        x = np.linspace(-2, 2, len(pole))
        radial = np.zeros((len(pole), 2, 3))
        radial[:, :, 0] = x[:, None]
        radial[:, 0, 2] = 0.18
        radial[:, 1, 2] = -0.18
        radius = np.full(radial.shape[:2], 0.75)
        anchors = np.tile(
            [[0, 0, 0], [0, 0, 0], [0, -3, 0], [0, -4, 0]], (len(pole), 1, 1)
        )
        guide = route(pole, radial, radius, anchors)
        corrected = radial + guide[:, None]
        self.assertGreater(np.linalg.norm(corrected, axis=2).min(), 1.14)
        # A nearest-point correction flips to the other side at x=0.
        self.assertLess(np.linalg.norm(np.diff(corrected, axis=0), axis=2).max(), 1.0)

    def test_hidden_props_do_not_create_catch_keys(self):
        names = ["Pole", "RightGrasp", "LeftGrasp"]
        nodes = [
            SimpleNamespace(
                name=name, scale=None, rotation=None, translation=None, children=[]
            )
            for name in names
        ]
        actor = SimpleNamespace(
            names={name: i for i, name in enumerate(names)},
            nodes=nodes,
            a=SimpleNamespace(scenes=[SimpleNamespace(nodes=range(len(names)))]),
        )
        angle = LAYOUTS["Guard B", "Right"].pivots[0][2]
        tracks = {
            ("RightCurl1", "rotation"): Rotation.from_euler(
                "x", np.array([0, 1, 0.5, 0])[:, None] * angle
            ).as_quat(),
            ("Pole", "scale"): np.array([[1.0] * 3] * 3 + [[0.0] * 3]),
        }
        np.testing.assert_allclose(
            fractions(tracks, "Guard B", "Right"), [0, 1, 0.5, 0]
        )
        np.testing.assert_array_equal(
            support_samples(actor, "Guard B", 1.0, tracks), [True, True, False]
        )

    def test_catch_keeps_both_endpoints_and_corrects_intermediate_rotations(self):
        n = 17
        anchors = np.tile([[0.0, 0, 0], [1, 0, 0], [2, -8, 0], [5, -14, 0]], (n, 1, 1))
        bases = np.tile(np.eye(3), (n, 4, 1, 1))
        progress = np.linspace(0, 1, n)
        center = np.tile([0.0, -4, 0], (n, 1))
        axis = np.array([0.0, 0, 1])
        targets = anchors[:, 3] + center
        targets[:, 0] += np.sin(progress * np.pi) * 2
        pose = close_arm(
            anchors,
            bases,
            center,
            axis,
            targets,
            np.tile(axis, (n, 1)),
            np.eye(3),
            progress,
        )
        np.testing.assert_array_equal(pose[[0, -1]], bases[[0, -1]])
        np.testing.assert_allclose(np.linalg.det(pose), 1, atol=1e-7)
        segments = np.vstack([np.diff(anchors[0], axis=0), center[0]])
        points = (pose @ segments[..., None]).sum(1)[..., 0]
        self.assertLess(abs(points[12, 0] - targets[12, 0]), 0.02)


class StopGrip(unittest.TestCase):
    def setUp(self):
        self.clip = {
            "name": UPRIGHT,
            "samplers": [{"input": 0}],
            "extras": {"frames": [[v, 0, 0] for v in (0, 0, 0, 1, 1, 1, 1)]},
        }
        self.times = np.array([0, 0.04, 0.08, 0.12, 0.20, 0.28, 0.32, 0.36, 0.44])
        self.actor = SimpleNamespace(get=lambda _: self.times)

    def test_spear_releases_after_penultimate_pose(self):
        np.testing.assert_allclose(
            native_times(self.clip), self.times[[0, 1, 2, 3, 4, 5, 7]]
        )
        amounts, positions = stop(self.actor, "Guard B", self.clip, {}, {})
        self.assertFalse(positions)
        np.testing.assert_allclose(amounts["Right"], [1, 1, 1, 1, 1, 1, 0.5, 0, 0])

    def test_halberd_swaps_only_for_alert_finish(self):
        names = [side + j for side in ("Left", "Right") for j in ARM]
        donors = {
            act: {name: np.tile([0.0, 0, 0, 1], (3, 1)) for name in names}
            for act in (WALK, ALERT_WALK)
        }
        for alert in (False, True):
            self.clip["name"] = ALERTED if alert else UPRIGHT
            tracks = {
                (name, "rotation"): np.tile([0.0, 0, 0, 1], (len(self.times), 1))
                for name in names
            }
            pole = np.tile([0.0, 0.0, 1.0], (len(self.times), 1))
            tracks["Pole", "translation"] = pole
            amounts, positions = stop(self.actor, "Guard A", self.clip, tracks, donors)
            np.testing.assert_array_equal(amounts["Left"][:5], [1, 1, 1, 1, 0])
            self.assertTrue((positions["Right"][:4] > positions["Left"][:4]).all())
            self.assertEqual(amounts["Left"][-1], float(alert))
            if alert:
                self.assertLess(positions["Right"][-1], positions["Left"][-1])
            self.assertIs(tracks["Pole", "translation"], pole)
