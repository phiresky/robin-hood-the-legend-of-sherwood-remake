"""Check shield attachment, clearance and interpolation on small synthetic poses."""

import importlib.util
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch
from scipy.spatial.transform import Rotation

from soldier_restore_shield import (
    blend_matrix,
    board_dist,
    build,
    collision_test,
    seated,
    sweep,
)


class ShieldRestoreTests(unittest.TestCase):
    def test_move_only_when_sheathed_and_released(self):
        blade = np.repeat(np.eye(3)[None], 5, axis=0)
        sheath = blade.copy()
        sheath[:, :2, :2] *= -1
        sheath[2] = np.eye(3)
        sheath[3] = 0
        socket = np.tile([7.0, 29.0, 1.5], (5, 1))
        hilt = socket - blade[:, :, 1] * 3.83
        hilt[1, 0] += 0.6
        closed = np.array([0, 0, 0, 0, 1])
        np.testing.assert_array_equal(
            seated(hilt, blade, socket, sheath, closed),
            [True, False, False, False, False],
        )

    def test_board_narrows_below_the_grip(self):
        points = np.array([[[6, 8, 1.8], [6, -12, 1.8], [1, 0, -1.6], [0, 14, 2]]])
        np.testing.assert_array_equal(
            board_dist(points) < 0, [[True, False, False, False]]
        )

    def test_rightward_slashes_take_the_same_clearance_arc(self):
        spans = {
            "StrikingRoundRightSword": slice(0, 4),
            "StrikingSemiroundRightSword": slice(4, 8),
        }
        values = sweep(spans, np.tile([2.0, 6.21, 6.47, 8.0], 2))
        np.testing.assert_allclose(values[:4], values[4:])
        self.assertGreater(values[1, 1], 6)
        self.assertGreater(values[2, 2], 6)
        np.testing.assert_allclose(values[[0, 3]], 0, atol=1e-8)

    def test_subframes_follow_shortest_arc_and_rest_is_finite(self):
        matrix = torch.tensor(
            Rotation.from_euler("y", [[170], [-170], [-170]], degrees=True).as_matrix(),
            requires_grad=True,
        )
        times = torch.tensor([0.25, 0.5, 0.75], dtype=torch.float64)
        output = blend_matrix(matrix, [0, 1], [1, 2], times)
        want = Rotation.from_euler("y", [[175], [180], [185]], degrees=True).as_matrix()
        np.testing.assert_allclose(output[0].detach().numpy(), want, atol=1.0e-10)
        np.testing.assert_allclose(
            output[1].detach().numpy(),
            matrix[1].detach().numpy()[None].repeat(3, axis=0),
            atol=1.0e-10,
        )
        output.sum().backward()
        self.assertTrue(torch.isfinite(matrix.grad).all())

    def test_preserve_source(self):
        path = Path("Soldier A.glb")
        with self.assertRaisesRegex(ValueError, "separate output"):
            build(path, path)

    @unittest.skipUnless(importlib.util.find_spec("vtkmodules"), "requires VTK")
    def test_triangle_contact_recomputes_after_motion(self):
        def part(view):
            attr = SimpleNamespace(POSITION=view)
            return SimpleNamespace(
                primitives=[SimpleNamespace(attributes=attr, indices=2)]
            )

        arrays = [
            np.array([[-2.0, -2.0, 0.0], [2.0, -2.0, 0.0], [0.0, 2.0, 0.0]]),
            np.array([[0.0, 0.0, -2.0], [0.0, 1.0, 2.0], [0.0, -1.0, 2.0]]),
            np.arange(3),
        ]
        actor = SimpleNamespace(
            names={"Shield": 0, "Sword": 1},
            nodes=[SimpleNamespace(mesh=k) for k in range(2)],
            a=SimpleNamespace(meshes=[part(0), part(1)]),
            get=arrays.__getitem__,
        )
        check = collision_test(SimpleNamespace(actor=actor, scale=1.0), "Sword")
        transform = np.eye(4)
        self.assertTrue(check(transform))
        transform[0, 3] = 4.0
        self.assertFalse(check(transform))
