"""Test anchored distance fields, visible triangles and joint derivatives."""

import unittest
from types import SimpleNamespace

import numpy as np
from scipy.spatial.transform import Rotation

from pose_contours import Contours, cameras, jacobian, trace


def quad(x, y, z):
    return np.array([[x, y, z], [x + 5, y, z], [x + 5, y + 5, z], [x, y + 5, z]], float)


FACES = np.array([[0, 1, 2], [0, 2, 3]])
VIEW = np.eye(3)[None]


class EdgeTests(unittest.TestCase):
    def test_native_facing_order(self):
        basis = cameras()
        np.testing.assert_allclose(
            basis @ basis.transpose(0, 2, 1),
            np.broadcast_to(np.eye(3), (16, 3, 3)),
            atol=1e-10,
        )
        np.testing.assert_allclose(basis[8, 0], [1, 0, 0], atol=1e-10)
        np.testing.assert_allclose(basis[4, 0], [0, 0, 1], atol=1e-10)

    def test_barycentric_samples_and_frontmost_triangle(self):
        surface = np.vstack([quad(4, -104, 0), quad(4, -104, 1)])
        xy = np.array([[0, -108]])
        d, iv, bary, uv, step = trace(
            surface, np.vstack([FACES, FACES + 4]), VIEW, xy, 14, 2
        )
        self.assertEqual(len(d), 40)
        self.assertGreaterEqual(iv.min(), 4)
        hit = (surface[iv] * bary[:, :, None]).sum(1)
        np.testing.assert_allclose(hit[:, :2], uv + xy[0] - 0.25 * step, atol=1.0e-6)
        np.testing.assert_allclose(hit[:, 2], 1.0, atol=1.0e-6)
        with self.assertRaisesRegex(ValueError, "outside"):
            trace(surface, FACES, VIEW, np.zeros((1, 2)), 14)

    def test_large_anchor_keeps_the_same_residual(self):
        def sample(x, y):
            mask = np.ones((5, 5), bool)
            reference = Contours([(None, mask, x, y)], VIEW)
            return reference.residuals(quad(x + 1.5, y, 0), FACES, 4)

        before, after = sample(2, 7), sample(15, -123)
        for a, b in zip(before, after, strict=True):
            np.testing.assert_allclose(a, b)
        _, _, normal, err, _ = before
        self.assertGreater(np.mean(normal[:, 0] * err), 0.25)

    def test_occluding_weapon_excludes_body(self):
        target = Contours([(None, np.ones((5, 5), bool), 0, 0)], VIEW)
        with self.assertRaisesRegex(ValueError, "occluded"):
            target.residuals(
                np.vstack([quad(0, 0, 0), quad(0, 0, 1)]),
                np.vstack([FACES, FACES + 4]),
                4,
            )

    def test_joint_gradient_against_finite_rotations(self):
        actor = SimpleNamespace(
            coords=np.column_stack([quad(3, 2, 5), np.ones(4)]),
            j=np.tile([0, 1], (4, 1)),
            w=np.array([[1.0, 0.0], [0.6, 0.4], [0.0, 1.0], [0.1, 0.9]]),
        )
        t = np.tile(np.eye(4)[:3], (2, 1, 1))
        t[1, :, 3] = [0.7, 1.0, -0.3]
        ancestry = np.array([[1.0, 0.0], [1.0, 1.0]])
        pivots = np.array([[1.0, 0.0, 3.0], [0.5, -1.0, 4.0]])
        weights = np.array([[0.25, 0.25, 0.5], [0.12, 0.3, 0.58]])
        normal = np.array([[1.0, -0.46, 0.1], [0.5, 0.57, 0.3]])
        j = jacobian(actor, FACES, weights, normal, t, ancestry, pivots)

        def value(d):
            points = np.einsum("ijk,vk->ivj", t, actor.coords)
            for i in [1, 0]:
                selected = ancestry[:, i].astype(bool)
                r = Rotation.from_rotvec(d[i * 3 : i * 3 + 3]).as_matrix()
                points[selected] = (points[selected] - pivots[i]) @ r.T + pivots[i]
            surface = (points * actor.w.T[:, :, None]).sum(0) + d[-3:]
            return np.einsum("ijk,ij,ik->i", surface[FACES], weights, normal)

        eps = 1.0e-5
        for direction in np.eye(9):
            actual = (value(eps * direction) - value(-eps * direction)) / (2 * eps)
            np.testing.assert_allclose(j @ direction, actual, atol=1.0e-8)
