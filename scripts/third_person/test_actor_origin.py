"""Only applied map relocations should affect the in-game 3D palette."""

import unittest
from types import SimpleNamespace

import numpy as np

from .actors import animation


class OriginTests(unittest.TestCase):
    def setUp(self):
        # The map changes underneath the climber when the last pose is reached.
        rotations = np.eye(4).reshape(1, 16)
        data = {
            0: rotations,
            1: np.array([0.0, 0.08, 0.12]),
            2: np.array([[0, -2, 0], [0, 0, 0], [0, 0, 0]]),
        }
        channels = [{"sampler": 0, "target": {"node": 2, "path": "translation"}}]
        clip = {
            "name": "Climb",
            "extras": {"actionId": 4, "frames": [[1], [0]]},
            "samplers": [{"input": 1, "output": 2, "interpolation": "STEP"}],
            "channels": channels,
        }
        self.model = SimpleNamespace(
            doc={"animations": [clip], "scenes": [{"nodes": [0, 1, 2]}]},
            nodes=[
                {"name": "Hips", "translation": [0, 0.50, 0]},
                {"name": "Staff", "translation": [0, 0.75, 0]},
                {"extras": {"mapOrigin": True}, "children": [3]},
                {"extras": {"spriteOrigin": True}, "translation": [0, 0.07, 0]},
            ],
            skin={"inverseBindMatrices": 0},
            bones=[0, 1],
            get=data.__getitem__,
        )
        self.actions = {"Climb": {"id": 4, "poses": 2}}

    def test_map_step_preserves_prop_contact_and_floor(self):
        _, palette, world = animation(self.model, self.actions)
        np.testing.assert_allclose(palette[:, :, 1, 3], [[2.50, 2.75], [0.50, 0.75]])
        np.testing.assert_allclose(world[:, 3, 1, 3], [0.07, 0.07])

    def test_without_map_registration(self):
        self.model.nodes[2].pop("extras")
        _, palette, _ = animation(self.model, self.actions)
        np.testing.assert_allclose(palette[:, :, 1, 3], [[0.50, 0.75], [0.50, 0.75]])

    def test_ambiguous_marker(self):
        self.model.nodes[1]["extras"] = {"mapOrigin": True}
        with self.assertRaises(ValueError):
            animation(self.model, self.actions)
