"""Small geometry checks for the outlaw draw and handoff corrections."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from scipy.spatial.transform import Rotation

import outlaw_restore as outlaw


class OutlawEquipment(unittest.TestCase):
    def test_shield_frame_preserves_outward_normal_and_upright(self):
        normal = np.array([[-0.9, 0.26, -0.32], [-0.04, 0.17, 0.98]])
        axis = np.array([[0.51, 0.67, -0.54], [0.08, 0.98, -0.18]])
        r = outlaw.plane_frame(axis, normal).as_matrix()
        np.testing.assert_allclose(r[:, :, 2], outlaw.unit(normal))
        self.assertTrue(np.all(r[:, 1, 1] > 0))
        np.testing.assert_allclose(np.linalg.det(r), 1)

    def test_shield_center_is_offset_from_braced_palm(self):
        hand = np.array([[1.0, 2.0, 3.0]])
        tr = {
            ("Shield", "rotation"): Rotation.identity(1).as_quat(),
            ("Shield", "translation"): np.zeros((1, 3)),
        }
        actor = SimpleNamespace(names={"Shield": 0})
        world = np.eye(4)[None, None]
        with patch.object(outlaw, "world_matrices", return_value=world), patch.object(
            outlaw, "grip", return_value=(hand.copy(), np.array([[0.0, 1.0, 0.0]]))
        ):
            outlaw.reseat(
                actor, 30, tr, "WillScarlet", {("Shield", "Right"): np.array([True])}
            )
        np.testing.assert_allclose(
            tr["Shield", "translation"] * 30, hand + [[0, 0, 2.2]]
        )

    def test_flail_slides_through_the_releasing_hand(self):
        actor = SimpleNamespace(names={"Flail": 0})
        world = np.repeat(np.eye(4)[None, None], 3, axis=0)
        q = Rotation.from_rotvec([[0, 0, -np.pi / 2]] * 3)
        world[:, 0, :3, :3] = q.as_matrix()
        tr = {
            ("Flail", "rotation"): q.as_quat(),
            ("Flail", "translation"): np.zeros((3, 3)),
            ("Flail", "scale"): np.ones((3, 3)),
        }
        right = np.array([False, False, True])
        palms = {
            "Left": np.array([[4.0, 1.0, 0.0], [3.0, 1.0, 0.0], [1.0, 1.0, 0.0]]),
            "Right": np.array([[-2.0, 1.0, 0.0], [-3.0, 1.0, 0.0], [-5.0, 1.0, 0.0]]),
        }

        def grip(a, px, w, bank, side):
            return palms[side].copy(), q.as_matrix()[:, :, 1]

        with patch.object(outlaw, "world_matrices", return_value=world), patch.object(
            outlaw, "grip", side_effect=grip
        ), patch.object(outlaw, "repair_links", return_value=np.zeros(3)):
            outlaw.reseat(
                actor,
                32,
                tr,
                "WillScarlet",
                {("Flail", "Right"): right, ("Flail", "Left"): ~right},
                np.array([0.0, 3.0, 6.0]),
            )
        expected = np.array([[4.0, 1.0, 0.0], [0.0, 1.0, 0.0], [-5.0, 1.0, 0.0]])
        np.testing.assert_allclose(tr["Flail", "translation"] * 32, expected, atol=1e-8)

    def test_input_must_not_be_overwritten(self):
        path = outlaw.Path("WillScarlet.glb")
        with self.assertRaises(ValueError):
            outlaw.build(path, path)


if __name__ == "__main__":
    unittest.main()
