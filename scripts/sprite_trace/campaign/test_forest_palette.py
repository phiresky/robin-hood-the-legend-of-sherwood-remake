"""Check the sprite-only costume, skin protection and unchanged GLB data."""

import os
import unittest
from pathlib import Path

import numpy as np
from scripts.third_person.actors import Model

import forest_palette as colors


class Palette(unittest.TestCase):
    def test_hat_and_feather_do_not_tint_the_face(self):
        parts = np.array(["head"] * 4)
        rgb = np.array([[162, 108, 65], [28, 20, 12], [50, 72, 30], [206, 26, 13]])
        gain = colors.palette(parts, np.zeros((4, 3)), rgb)
        np.testing.assert_array_equal(gain[:2], np.ones((2, 3)))
        self.assertLess(gain[2, 2], 1)
        self.assertGreater(gain[3, 0], 1)

    def test_symmetric_hose_shading_and_distinct_cuffs(self):
        parts = np.array(["hose"] * 6 + ["wrist"] * 2)
        xyz = np.zeros((len(parts), 3))
        xyz[:, 0] = [-4, 4] * 4
        xyz[:, 1] = [8, 8, 15, 15, 22, 22, 38, 38]
        rgb = np.tile([92, 161, 41], (len(parts), 1))
        rgb[-1] = [55, 33, 21]
        g = colors.palette(parts, xyz, rgb)
        np.testing.assert_array_equal(g[:6:2], g[1:6:2])
        self.assertTrue((g[0] < g[2]).all() and (g[2] < g[4]).all())
        self.assertGreater(g[6, 1], g[7, 1])

    def test_reject_duplicate_and_unbounded_tints(self):
        primitive = {"attributes": {"POSITION": 0}}
        doc = {"accessors": [{"count": 2}], "bufferViews": []}
        data = bytearray()
        for bad in ((0, 1, 1), (1, 2, 1), (1, 1, np.nan)):
            with self.assertRaises(ValueError):
                colors.append(doc, data, primitive, bad)
        colors.append(doc, data, primitive, (1, 0.75, 1.5))
        self.assertEqual(data, bytes([128, 96, 192, 255] * 2))
        with self.assertRaises(ValueError):
            colors.append(doc, data, primitive, (1, 1, 1))

    @unittest.skipUnless(
        os.getenv("FOREST_STRIDE") and os.getenv("FOREST_PALETTE"),
        "set FOREST_STRIDE and FOREST_PALETTE to compare full GLBs",
    )
    def test_only_sprite_data_appended(self):
        before = Model(Path(os.environ["FOREST_STRIDE"]))
        after = Model(Path(os.environ["FOREST_PALETTE"]))
        self.assertEqual(before.data, after.data[: len(before.data)])
        doc = after.doc
        changed = []
        for mesh in doc["meshes"]:
            for primitive in mesh["primitives"]:
                attr = primitive["attributes"]
                index = attr.pop(colors.ATTRIBUTE, None)
                if index is None:
                    continue
                tint = after.get(index)
                self.assertEqual(tint.shape, (len(after.get(attr["POSITION"])), 4))
                self.assertEqual(tint.dtype, np.uint8)
                self.assertTrue((tint[:, 3] == 255).all())
                changed.append(index)
        n = len(before.doc["accessors"])
        self.assertEqual(sorted(changed), list(range(n, n + 4)))
        del doc["accessors"][n:]
        del doc["bufferViews"][len(before.doc["bufferViews"]) :]
        doc["buffers"][0]["byteLength"] = before.doc["buffers"][0]["byteLength"]
        self.assertEqual(before.doc, doc)
