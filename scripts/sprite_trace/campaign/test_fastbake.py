"""Renderer profile tests with a raised triangle and a separate ground shadow."""

import unittest
from types import SimpleNamespace

import numpy as np
from PIL import Image

from fastbake import STYLES, Fast, _gain, _gains


def triangle():
    vertices = np.array([[-1, 2, -1], [1, 2, -1], [0, 2, 1]], dtype="f")
    attrs = SimpleNamespace(
        POSITION=vertices,
        NORMAL=np.tile([0, 1, 0], (3, 1)),
        TEXCOORD_0=None,
        COLOR_0=np.full((3, 3), 0.1),
        JOINTS_0=None,
    )
    mesh = SimpleNamespace(
        primitives=[SimpleNamespace(attributes=attrs, indices=np.arange(3))]
    )
    return SimpleNamespace(
        transforms=lambda: None,
        skin=lambda _: np.array([[0, 0, 0], [0, 2, 0]]),
        render_atlas=lambda: (Image.new("RGB", (1, 1)), None),
        a=SimpleNamespace(
            asset=SimpleNamespace(extras={}), meshes=[mesh], animations=[]
        ),
        nodes=[SimpleNamespace(mesh=0)],
        ids=[],
        get=lambda data: data,
    )


class BakeTests(unittest.TestCase):
    def test_helmet_scale_override(self):
        model = triangle()
        self.assertEqual(Fast("RobinHood", 24, 1, model=model).zoom, 24)
        model.a.asset.extras["spriteReferenceHeight"] = 3
        self.assertEqual(Fast("RobinHood", 24, 1, model=model).zoom, 16)

    def test_gain_table(self):
        self.assertEqual(len(_gains()), 83)
        for bank in _gains():
            self.assertEqual(len(_gain(bank)), 3)
        with self.assertRaises(ValueError):
            _gain("Missing")

    def test_default_and_calibrated(self):
        model = triangle()
        matrix = np.eye(4, dtype="f")
        sharp = Fast("RobinHood", 24, 1, model=model)
        calibrated = Fast("RobinHood", 24, 1, STYLES["calibrated"], model=model)
        self.assertEqual(sharp.bake.__name__, "bake")
        self.assertEqual(calibrated.bake.__name__, "bake_calibrated")
        self.assertEqual(sharp.style, 3)

        def positions(mask, x, y):
            yy, xx = np.nonzero(mask)
            return set(zip(xx + x, yy + y, strict=True))

        def masks(actor):
            for raw, w, h, x, y in actor.render(matrix):
                rgb = np.frombuffer(raw, "u1").reshape(h, w, 3)

                yield (
                    positions(rgb[:, :, 0] > 0, x, y),
                    positions((rgb == [0, 0, 255]).all(2), x, y),
                )

        for (body, shadow), (lit, expanded) in zip(
            masks(sharp), masks(calibrated), strict=True
        ):
            self.assertEqual(body, lit)
            self.assertTrue(shadow)
            expected = shadow | {
                (x + dx, y + dy)
                for x, y in shadow
                for dx, dy in ((0, 1), (0, -1), (1, 0), (-1, 0))
            }
            self.assertEqual(expanded, expected - body)
