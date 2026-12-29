"""Regression cases for feet measured in bind and playback space."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import foot_heading as fh
import numpy as np
from scipy.spatial.transform import Rotation


class Heading(unittest.TestCase):
    def test_sole_axis_includes_bind_yaw(self):
        local = np.array(
            [
                [x, y, z]
                for x in [-0.05, 0.05]
                for y in [0, 0.02, 0.22]
                for z in np.linspace(-0.08, 0.22, 6)
            ]
        )
        yaw = Rotation.from_euler("y", 27, degrees=True)
        a = SimpleNamespace(
            names={"LeftFoot": 0, "LeftToeBase": 1},
            ids=[0, 1],
            w=np.ones((len(local), 1)),
            j=np.zeros((len(local), 1), int),
            v=yaw.apply(local),
        )
        bind = np.tile(np.eye(4), (2, 1, 1))
        base, _ = fh.sole(a, bind, "Left")
        np.testing.assert_allclose(base, yaw.as_matrix(), atol=1.0e-6)

    def test_steep_push_off_does_not_reverse_heading(self):
        pose = Rotation.from_euler("YX", [[10, 99]], degrees=True).as_matrix()
        delta = fh.adjusted(pose, np.eye(3), np.eye(3)[None], "Left", np.zeros(1), True)
        angle = Rotation.from_matrix(
            Rotation.from_rotvec(delta).as_matrix() @ pose
        ).as_euler("YZX", degrees=True)
        self.assertAlmostEqual(angle[0, 0], 10, delta=0.5)
        self.assertTrue(65 < angle[0, 2] < 90)

    def test_inserted_keys_share_the_loop_seam(self):
        w = fh.weights(np.array([0, 0.01, 0.04, 0.14, 0.2]), True)
        np.testing.assert_allclose(w[0], w[-1])
        np.testing.assert_allclose(w.sum(1), 1)
        self.assertGreater(w[0, 1], w[0, 2])

    def test_sunken_heels_keep_lengths_and_bend_direction(self):
        names = ["Hips"] + [s + t for s in fh.SIDES for t in ("UpLeg", "Leg", "Foot")]
        a = SimpleNamespace(
            names={n: i for i, n in enumerate(names)},
            nodes=[SimpleNamespace(name=n) for n in names],
            v=np.array([[0, 0, 0], [0, 1.8, 0]]),
        )
        bind = np.tile(np.eye(4), (7, 1, 1))
        bind[1:4, :3, 3] = bind[4:, :3, 3] = [
            [0, 0.96, 0],
            [0, 0.54, 0.08],
            [0, 0.12, 0],
        ]
        world = np.tile(bind, (3, 1, 1, 1))
        world[:, [3, 6], 1, 3] = 0.08
        points = np.array([[0, -0.12, -0.07], [0, -0.12, 0.15]])
        boots = {s: (np.eye(3), points) for s in fh.SIDES}
        tr = {}
        with patch.object(fh, "world_matrices", return_value=world):
            stats = fh.solve(
                a, bind, boots, tr, "WaitingUpright", np.array([0, 0.04, 0.08]), True
            )
        self.assertTrue((abs(stats[:, 1]) < 0.011).all())
        for s in fh.SIDES:
            thigh = Rotation.from_quat(tr[s + "UpLeg", "rotation"])
            shin = thigh * Rotation.from_quat(tr[s + "Leg", "rotation"])
            knee = thigh.apply([0, -0.42, 0.08])
            foot = knee + shin.apply([0, -0.46, -0.08])
            np.testing.assert_allclose(
                foot[:, 1] + 0.96 - 0.12, stats[:3, 1], atol=1.0e-6
            )
            self.assertTrue((knee[:, 2] > 0).all())


if __name__ == "__main__":
    unittest.main()
