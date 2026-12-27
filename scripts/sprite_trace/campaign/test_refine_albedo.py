"""Small regressions for diffuse fitting and multi-view validation."""

import unittest
from types import SimpleNamespace

import numpy as np
from PIL import Image
from pixel_texture import _training
from reconstruct_score import sample
from refine_albedo import _fit, _rejections, _split


class AlbedoTests(unittest.TestCase):
    def test_disjoint_sampling(self):
        actions = {f"Striking{i}": {"poses": 8, "directions": 16} for i in range(24)}
        actions["WaitingHidden"] = {"poses": 16, "directions": 16}
        actions["Special"] = {"poses": 16, "directions": 32}
        prior = set(sample(actions))
        prior.update(
            (name, k)
            for name, keys in _training(actions, limit=36).items()
            for k in keys
        )
        training, held = _split(actions)
        train = {(n, k) for n, keys in training.items() for k in keys}
        self.assertEqual(len(train), 40)
        self.assertEqual(len(set(held)), 16)
        self.assertTrue(train.isdisjoint(held))
        self.assertTrue(prior.isdisjoint(train | set(held)))
        self.assertTrue(all(n.startswith("Striking") for n, _ in train | set(held)))
        self.assertIsNone(_split(dict(list(actions.items())[:4])))

    def test_visibility_and_seams(self):
        # Vertices 0 and 3 coincide but use different texture coordinates.
        # The second component has no observations.
        actor = SimpleNamespace(
            v=np.array(
                [
                    [0, 0, 0],
                    [1, 0, 0],
                    [0, 1, 0],
                    [0, 0, 0],
                    [1, 1, 0],
                    [4, 0, 0],
                    [4, 1, 0],
                    [5, 0, 0],
                ],
                "f",
            ),
            faces=np.array([[0, 1, 2], [3, 2, 4], [5, 6, 7]]),
            uv=np.arange(16, dtype="f").reshape(-1, 2) / 16,
            pic=Image.new("RGB", (32, 32), (96, 96, 96)),
        )
        n = 96
        obs = (
            np.zeros(n, "i"),
            np.tile(np.array([0.5, 0.2, 0.3], "f"), (n, 1)),
            np.ones((n, 3), "f"),
            np.tile(np.array([2, -2, 0], "f"), (n, 1)),
            np.ones(n, "f"),
        )
        field = _fit(actor, [obs])
        self.assertTrue(np.allclose(field[0], field[3]))
        self.assertTrue(np.allclose(field[5:], 0))
        self.assertTrue(np.allclose(np.exp(field[0]), [1.53, 0.67, 1]))

    def test_reject_outliers(self):
        old = np.full((16, 16, 4), 20.0)
        new = old.copy()
        new[:, :, 1] -= 2
        self.assertFalse(_rejections(old, new))
        new[:, 5, 1] += 3
        self.assertEqual(_rejections(old, new), ["direction regression"])
        new[0, 5, 1] += 8
        self.assertIn("individual view regression", _rejections(old, new))
        new[:, :, 2] += 3
        self.assertIn("contrast regression", _rejections(old, new))
        new[0, 0, 0] += 1
        with self.assertRaisesRegex(ValueError, "coverage"):
            _rejections(old, new)
