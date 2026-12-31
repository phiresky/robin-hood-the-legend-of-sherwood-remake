"""Verify the painted crossbow at the original sprite scale and in the full rig."""

import os
import unittest
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image
from scripts.third_person.actors import Model, material_index

import stock_surface as finish
from prop_normals import rigid


class Materials(unittest.TestCase):
    def test_strips_are_opaque_distinct_and_repeatable(self):
        image = finish.texture()
        self.assertEqual(image.mode, "RGB")
        self.assertEqual(image.size, (finish.WIDTH, finish.HEIGHT))
        source = np.asarray(image)
        np.testing.assert_array_equal(source, np.asarray(finish.texture()))
        for y, stop in finish.STRIPS:
            self.assertGreater(source[y:stop].std(axis=(0, 1)).mean(), 5.0)
        wood = source[slice(*finish.STRIPS[finish.SIDE])].mean(axis=(0, 1))
        metal = source[slice(*finish.STRIPS[finish.STIRRUP])].mean(axis=(0, 1))
        self.assertGreater(wood[0], wood[2] + 30)
        self.assertLess(np.ptp(metal), 20)

    def test_unrelated_bow_is_rejected(self):
        for size in (43, 701, 703):
            values = np.ones((size, 3))
            with self.assertRaises(ValueError):
                finish.unwrap(values, values)


@unittest.skipUnless(
    os.getenv("STOCK_SURFACE_INPUT") and os.getenv("STOCK_SURFACE_OUTPUT"),
    "Set STOCK_SURFACE_INPUT and STOCK_SURFACE_OUTPUT for the paired crossbow rigs",
)
class Packed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before = Model(Path(os.environ["STOCK_SURFACE_INPUT"]))
        cls.after = Model(Path(os.environ["STOCK_SURFACE_OUTPUT"]))

    def test_unchanged_contact_surfaces_and_uniforms(self):
        a, b = self.before, self.after
        self.assertEqual(a.nodes, b.nodes)
        self.assertEqual(a.doc["extensions"], b.doc["extensions"])
        self.assertFalse(list(rigid(b)))
        self.assertEqual(len(b.doc["images"]), len(a.doc["images"]) + 1)
        for src, dst in zip(a.doc["images"], b.doc["images"][:-1], strict=True):
            self.assertEqual(a.view(src["bufferView"]), b.view(dst["bufferView"]))
        for start, end in zip(a.doc["meshes"], b.doc["meshes"], strict=True):
            for src, dst in zip(start["primitives"], end["primitives"], strict=True):
                x, y = src["attributes"], dst["attributes"]
                ix = a.get(src["indices"]).reshape(-1)
                jx = b.get(dst["indices"]).reshape(-1)
                self.assertEqual(ix.shape, jx.shape)
                np.testing.assert_array_equal(
                    a.get(x["POSITION"])[ix], b.get(y["POSITION"])[jx]
                )
                if "COLOR_0" in x and "TEXCOORD_0" in y:
                    self.assertNotEqual(src["material"], dst["material"])
                    self.assertEqual(y.keys(), {"POSITION", "NORMAL", "TEXCOORD_0"})
                else:
                    for variant in range(6):
                        self.assertEqual(
                            material_index(a.doc, src, variant),
                            material_index(b.doc, dst, variant),
                        )
                    self.assertEqual(x.keys(), y.keys())
                    for k in x.keys() - {"POSITION", "NORMAL"}:
                        np.testing.assert_array_equal(a.get(x[k])[ix], b.get(y[k])[jx])
                if len(a.get(x["NORMAL"])) == len(b.get(y["NORMAL"])):
                    np.testing.assert_array_equal(
                        a.get(x["NORMAL"]), b.get(y["NORMAL"])
                    )
                else:
                    np.testing.assert_allclose(
                        np.linalg.norm(b.get(y["NORMAL"]), axis=1), 1.0, atol=1.0e-5
                    )

    def test_stock_uses_the_same_atlas_for_all_six_colors(self):
        b = self.after
        node = next(p for p in b.nodes if p.get("name") == "Crossbow")
        (pr,) = b.doc["meshes"][node["mesh"]]["primitives"]
        attr = pr["attributes"]
        uv = b.get(attr["TEXCOORD_0"])
        self.assertEqual(len(uv), len(b.get(attr["POSITION"])))
        self.assertTrue(((uv > 0) & (uv < 1)).all())
        tri = b.get(pr["indices"]).reshape(-1, 3)
        v = uv[tri, 1] * finish.HEIGHT
        strip = np.searchsorted([hi for _, hi in finish.STRIPS], v)
        self.assertTrue((np.ptp(strip, axis=1) == 0).all())
        for slot in range(6):
            index = material_index(b.doc, pr, slot)
            self.assertEqual(index, pr["material"])
        mat = b.doc["materials"][pr["material"]]["pbrMetallicRoughness"]
        tex = b.doc["textures"][mat["baseColorTexture"]["index"]]
        image = b.doc["images"][tex["source"]]
        with Image.open(BytesIO(b.view(image["bufferView"]))) as decoded:
            np.testing.assert_array_equal(
                np.asarray(decoded), np.asarray(finish.texture())
            )

    def test_all_motion_channels(self):
        a, b = self.before, self.after
        for src, dst in zip(a.doc["animations"], b.doc["animations"], strict=True):
            self.assertEqual(src["name"], dst["name"])
            self.assertEqual(src["extras"], dst["extras"])
            self.assertEqual(src["channels"], dst["channels"])
            for p, q in zip(src["samplers"], dst["samplers"], strict=True):
                self.assertEqual(p.get("interpolation"), q.get("interpolation"))
                for key in ("input", "output"):
                    self.assertEqual(
                        a.get(p[key]).tobytes(), b.get(q[key]).tobytes(), src["name"]
                    )


if __name__ == "__main__":
    unittest.main()
