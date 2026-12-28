"""Exercise batched transforms used to inspect interpolated grips."""

import unittest
from types import SimpleNamespace

import numpy as np
from scipy.spatial.transform import Rotation

from halberd_playback import world_matrices


class PlaybackTests(unittest.TestCase):
    def test_scaled_parent_and_child(self):
        def node(name, children, position):
            return SimpleNamespace(
                name=name,
                children=children,
                rotation=None,
                translation=position,
                scale=None,
            )

        a = SimpleNamespace(
            nodes=[node("wrist", [1], [1, 0, 0]), node("finger", [], [1, 0, 0])],
            a=SimpleNamespace(scenes=[SimpleNamespace(nodes=[0])]),
        )
        tr = {
            ("wrist", "rotation"): Rotation.from_euler(
                "z", [[0], [90], [180]], degrees=True
            ).as_quat(),
            ("wrist", "scale"): np.array([[1, 1, 1], [2, 2, 2], [3, 3, 3]]),
        }
        world = world_matrices(a, tr)
        np.testing.assert_allclose(
            world[:, 1, :3, 3], [[2, 0, 0], [1, 2, 0], [-2, 0, 0]], atol=1e-7
        )
