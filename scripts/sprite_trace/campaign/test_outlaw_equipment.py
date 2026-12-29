import unittest

import numpy as np

from outlaw_equipment_mesh import handle, hatchet, head, painted_face, shield


class EquipmentGeometry(unittest.TestCase):
    def assert_mesh(self, mesh):
        v, n, c, f = mesh
        self.assertTrue(len(v) < 65536)
        self.assertEqual(v.shape, n.shape)
        self.assertEqual(v.shape, c.shape)
        self.assertTrue(np.all(np.isfinite([v, n, c])))
        np.testing.assert_allclose(np.linalg.norm(n, axis=1), 1.0, atol=1e-5)
        self.assertTrue((c >= 0).all() and (c <= 1).all())
        self.assertTrue(f.min() >= 0 and f.max() < len(v))
        a, b, d = v[f].transpose(1, 0, 2)
        self.assertGreater(np.linalg.norm(np.cross(b - a, d - a), axis=1).min(), 1e-7)

    def test_staff_eye_remains_inside_ferrule(self):
        for mesh, lo, hi in [(handle(), -3.248, 12.936), (hatchet(), -4.41, 8.036)]:
            self.assert_mesh(mesh)
            y = mesh[0][:, 1]
            np.testing.assert_allclose([y.min(), y.max()], [lo, hi])
        self.assert_mesh(head())
        self.assertLess(head()[0][:, 1].min(), 0.0)
        self.assertGreater(head()[0][:, 1].max(), 4.0)

    def test_shield_extents_and_inner_handle(self):
        mesh = shield(painted_face())
        self.assert_mesh(mesh)
        v = mesh[0]
        np.testing.assert_allclose(v[:, :2].max(0), [8.12, 12.544])
        np.testing.assert_allclose(v[:, :2].min(0), [-8.12, -12.544])
        grip = v[(v[:, 2] < -1.0) & (np.abs(v[:, 1]) < 3.6)]
        self.assertGreater(len(grip), 0)
        np.testing.assert_allclose(grip.mean(0), [0, 0, -2.2], atol=1.0e-6)
