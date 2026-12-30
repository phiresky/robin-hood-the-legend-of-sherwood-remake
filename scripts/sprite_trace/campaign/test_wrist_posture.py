"""Small geometric regressions for the wrist posture pass."""

import unittest
from types import SimpleNamespace

import numpy as np
from scipy.spatial.transform import Rotation
from wrist_posture import accepted, affine, bend, pose, repose, strain_basis


class WristPosture(unittest.TestCase):
    def setUp(self):
        self.rest = np.repeat(np.eye(3)[None], 3, axis=0)
        self.r = Rotation.from_euler(
            "z", [[10.0], [75.0], [-123.0]], degrees=True
        ).as_matrix()[None]
        self.seg = np.array([[7.0, 0.0, 0.0], [8.0, 0.0, 0.0]])
        self.held = (np.array([2.0, 0.0, 0.0]), np.array([0.0, 0.0, 1.0]), False)

    def test_swivel_preserves_contact_point_and_rod_direction(self):
        proposed = repose(
            self.r,
            self.rest,
            self.seg,
            self.held,
            np.array([[0.4, -0.23, -0.33, 0.24]]),
        )
        before = pose(self.r, self.seg, self.held)
        after = pose(proposed, self.seg, self.held)
        self.assertGreater(np.linalg.norm(before[0] - after[0]), 0.25)
        np.testing.assert_allclose(before[2:], after[2:], atol=1.0e-10)
        np.testing.assert_allclose(np.linalg.det(proposed), 1.0, atol=1.0e-10)
        self.assertAlmostEqual(np.linalg.norm(after[0]), 7.0)
        self.assertAlmostEqual(np.linalg.norm(after[1] - after[0]), 8.0)

    def test_open_hand_can_unfold_without_losing_palm_center(self):
        contact = (*self.held[:2], True)
        proposed = repose(
            self.r, self.rest, self.seg, contact, np.array([[0.45, 0.0, 0.0, 0.0]])
        )
        self.assertLess(bend(proposed, self.rest)[0, 2], bend(self.r, self.rest)[0, 2])
        np.testing.assert_allclose(
            pose(self.r, self.seg, contact)[2],
            pose(proposed, self.seg, contact)[2],
            atol=1.0e-10,
        )

    def test_idle_parameters_do_not_move_a_straight_arm(self):
        source = self.rest[None]
        result = repose(source, self.rest, self.seg, self.held, np.zeros((1, 4)))
        np.testing.assert_array_equal(result, source)

    def test_strain_basis_reconstructs_edges_on_a_scaled_rig(self):
        # Mix shoulder, arm, forearm, hand and curled finger contributions.
        a = SimpleNamespace(
            names={
                f"Right{k}": i
                for i, k in enumerate(("Shoulder", "Arm", "ForeArm", "Hand", "Curl1"))
            }
        )
        rng = np.random.default_rng(42)
        surface = SimpleNamespace(
            nodes=np.arange(5),
            group=np.array([-1, 0, 1, -1, -1]),
            edges=np.arange(7),
            local=rng.normal(size=(7, 5, 4)),
        )
        # Both endpoints have unit skin weights, so the homogeneous edge sum vanishes.
        surface.local[:, :, 3] -= surface.local[:, :, 3].mean(axis=1, keepdims=True)
        px = 30

        def world(r):
            w = np.broadcast_to(np.eye(4), (5, 4, 4)).copy()
            w[1:4, :3, :] = affine(r, self.seg, px).reshape(3, 3, 4).transpose(1, 0, 2)
            w[4] = w[3]
            w[4, :3, 3] += 0.11 * w[3, :3, 0]
            w[:, :3, :3] *= 0.01
            parent = np.eye(4)
            parent[:3, :3] = Rotation.from_rotvec([0.2, 0.3, 0.2]).as_matrix()
            parent[:3, 3] = [0.1, 1.3, -0.24]
            return (parent @ w)[None]

        basis, residual = strain_basis(a, "Right", world(self.r), surface, px)
        moved = repose(
            self.r, self.rest, self.seg, self.held, np.array([[0.25, 0.25, -0.2, 0.1]])
        )
        expected = np.einsum("njcd,ejd->nce", world(moved)[:, :, :3, :], surface.local)
        expected = Rotation.from_rotvec([0.2, 0.3, 0.2]).as_matrix().T @ expected
        np.testing.assert_allclose(
            affine(moved, self.seg, px) @ basis + residual, expected, atol=1.0e-11
        )

    def test_rejects_greater_physical_cost_or_another_severe_joint(self):
        old = np.radians([105.0, 122.0, 163.0])
        better = np.radians([108.0, 118.0, 84.0])
        self.assertTrue(accepted(old, better, 0.08, 0.07))
        self.assertFalse(accepted(old, better, 0.08, 0.081))
        self.assertFalse(accepted(old, np.radians([108.0, 168.0, 84.0]), 0.08, 0.07))
        self.assertFalse(accepted(old, old, 0.08, 0.07))


if __name__ == "__main__":
    unittest.main()
