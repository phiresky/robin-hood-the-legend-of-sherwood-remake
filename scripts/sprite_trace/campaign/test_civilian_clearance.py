"""Surface gaps and arm corrections independent of campaign assets."""

import unittest
from types import SimpleNamespace
import numpy as np
from scipy.spatial.transform import Rotation
from civilian_clearance import NORMALS, constraints, world_matrices


class ClearanceTests(unittest.TestCase):
    def test_axes_are_unit_length_and_symmetric(self):
        np.testing.assert_allclose(np.linalg.norm(NORMALS, axis=1), 1)
        np.testing.assert_allclose(NORMALS, -NORMALS[::-1])

    def test_hand_penetration_gradient(self):
        box = np.mgrid[-1:2:2, -1:2:2, -1:2:2].reshape(3, -1).T
        groups = [
            np.broadcast_to(box, (2, 8, 3)).copy().astype(float) for _ in range(8)
        ]
        groups[5][:, :, 2] += np.array([1.5, 2.4])[:, None]
        pivots = np.zeros((2, 6, 3))
        pivots[:, :, 1] = 3
        axes = np.broadcast_to(np.eye(3), (2, 6, 3, 3))
        jac, gap = constraints(groups, pivots, axes)
        # The fifth test is for the left hand against the torso.
        np.testing.assert_allclose(gap[:, 4], [-0.5, 0.4])
        np.testing.assert_allclose(jac[:, 4, 9:], 0)
        np.testing.assert_array_less(jac[:, 4, 0], 0)
        for k in range(2):
            R = Rotation.from_rotvec(0.03 * jac[k, 4, :3])
            groups[5][k] = R.apply(groups[5][k] - pivots[k, 0]) + pivots[k, 0]
        np.testing.assert_array_less(
            gap[:, 4], constraints(groups, pivots, axes)[1][:, 4]
        )

    def test_forward_kinematics_tracks_each_frame(self):
        def joint(name, x, children):
            return SimpleNamespace(
                name=name,
                children=children,
                rotation=None,
                translation=[x, 0, 0],
                scale=None,
            )

        a = SimpleNamespace(
            nodes=[joint("parent", 0, [1]), joint("child", 1, [])],
            a=SimpleNamespace(scenes=[SimpleNamespace(nodes=[0])]),
        )
        tr = {
            ("parent", "rotation"): Rotation.from_euler(
                "z", [[0], [90]], degrees=True
            ).as_quat()
        }
        actual = world_matrices(a, tr)
        np.testing.assert_allclose(
            actual[:, 1, :3, 3], [[1, 0, 0], [0, 1, 0]], atol=1e-8
        )


if __name__ == "__main__":
    unittest.main()
