"""Upper body corrections must preserve the gripped object in both palms."""

import unittest
from types import SimpleNamespace

import numpy as np
from scipy.spatial.transform import Rotation

from duelist_outline import damped, improved, transform
from stock_playback import world_matrices


class Outline(unittest.TestCase):
    def test_world_hand_contact_survives_two_pivots(self):
        names = {}
        nodes = []

        def bone(name, translation, parent=None):
            names[name] = len(nodes)
            if parent:
                nodes[names[parent]].children.append(len(nodes))
            nodes.append(
                SimpleNamespace(
                    name=name,
                    rotation=None,
                    scale=None,
                    translation=translation,
                    children=[],
                )
            )

        bone("Hips", [0.2, 0.9, -0.5])
        bone("Spine02", [0.0, 0.1, 0.0], "Hips")
        for side, sign in (("Left", -1), ("Right", 1)):
            bone(side + "Shoulder", [0.13 * sign, 0.4, 0.0], "Spine02")
            bone(side + "Arm", [0.11 * sign, -0.1, 0.04], side + "Shoulder")
            bone(side + "Hand", [-0.08 * sign, -0.32, 0.24], side + "Arm")
        bone("Axe", [0.0, 0.0, 0.0])
        scene = SimpleNamespace(nodes=[names["Hips"], names["Axe"]])
        a = SimpleNamespace(nodes=nodes, names=names, a=SimpleNamespace(scenes=[scene]))
        rng = np.random.default_rng(413)
        tr = {
            (node.name, "rotation"): Rotation.from_rotvec(
                rng.normal(size=(8, 3)) * 0.25
            ).as_quat()
            for node in nodes
        }
        tr["Axe", "translation"] = rng.normal(size=(8, 3))
        w = world_matrices(a, tr)
        transform(a, w, tr, rng.uniform(-0.15, 0.15, size=(8, 4)))
        q = world_matrices(a, tr)
        np.testing.assert_array_equal(w[:, names["Hips"]], q[:, names["Hips"]])
        for hand in ("LeftHand", "RightHand"):
            before = np.linalg.solve(w[:, names[hand]], w[:, names["Axe"]])
            after = np.linalg.solve(q[:, names[hand]], q[:, names["Axe"]])
            np.testing.assert_allclose(before, after, atol=1e-8)

    def test_weighted_and_unweighted_improvement_required(self):
        clip = {"extras": {"frames": [[1, 0, 0], [20, 0, 0]]}}
        base = np.full((2, 16), 0.6)
        for delta in [[0.08, -0.01], [-0.06, 0.03], [0, 0]]:
            self.assertFalse(improved(clip, base, base + np.array(delta)[:, None]))
        self.assertTrue(improved(clip, base, base + 0.02))

    def test_limit_at_interpolation_sample_preserves_endpoints(self):
        times = np.arange(7)
        ids = [0, 2, 4, 6]
        delta = np.zeros(13)
        delta[7 + 3] = 1
        for loop in [True, False]:
            scales = damped(times, ids, loop, delta)
            self.assertAlmostEqual(scales[3], 0.43)
            self.assertEqual(scales[0], 0.43 if loop else 1.0)
            self.assertEqual(scales[6], scales[0 if loop else 4])
            with self.subTest(loop=loop):
                np.testing.assert_allclose(
                    scales[1::2], (scales[:-1:2] + scales[2::2]) / 2
                )
