"""Exercise the uniform-specific tint streams without changing model data."""

import os
import unittest
from pathlib import Path

import numpy as np
from scripts.third_person.actors import Model, material_index

from fastbake import tint_attribute
from shield_palette import board_gain, body_gain


class Palette(unittest.TestCase):
    def test_uniform_color_switch_avoids_exposed_skin(self):
        names = [
            "LeftHand",
            "RightCurl1",
            "neck",
            "headfront",
            "LeftLeg",
            "RightLeg",
            "LeftToeBase",
        ]
        xyz = np.zeros((len(names), 3))
        xyz[:, 1] = [32, 32, 49, 49, 10, 10, 1]
        base = np.full_like(xyz, 58)
        gains = np.stack([body_gain(names, xyz, base, i) for i in range(6)])
        self.assertTrue((gains[:, :4] == 1).all())
        np.testing.assert_array_equal(gains[:, 4], gains[:, 5])
        self.assertTrue((gains[:3] == gains[0]).all())
        self.assertGreater(gains[0, 4, 0], gains[3, 4, 0])
        self.assertGreaterEqual(gains.min(), 0.5)
        self.assertLessEqual(gains.max(), 1.75)
        with self.assertRaises(ValueError):
            body_gain(names, xyz, base, 6)

    def test_shield_reverse_is_darker_in_every_uniform(self):
        normals = np.array([[0, 0, -1], [0, 0, 1], [0, 1, 0]])
        for i in range(6):
            reverse, face, rim = board_gain(normals, i)
            self.assertTrue((reverse < face).all())
            self.assertTrue((reverse < rim).all())

    @unittest.skipUnless(
        os.getenv("SHIELD_LIVERY") and os.getenv("SHIELD_SPRITE"),
        "set SHIELD_LIVERY and SHIELD_SPRITE to compare Soldier A exports",
    )
    def test_full_size_unchanged_and_every_material_resolves(self):
        before, after = [
            Model(Path(os.environ[k])) for k in ("SHIELD_LIVERY", "SHIELD_SPRITE")
        ]
        self.assertTrue(after.data[: len(before.data)] == before.data)
        old, new = before.doc, after.doc
        start = len(old["accessors"])
        used = set()
        count = 0
        for mesh in new["meshes"]:
            for primitive in mesh["primitives"]:
                attr = primitive["attributes"]
                if tint_attribute() not in attr:
                    continue
                count += 1
                n = len(after.get(attr["POSITION"]))
                for i in range(6):
                    index = material_index(new, primitive, i)
                    extra = new["materials"][index].get("extras", {})
                    key = tint_attribute(extra.get("spriteTintSlot"))
                    stream = attr[key]
                    self.assertGreaterEqual(stream, start)
                    used.add(stream)
                    tint = after.get(stream)
                    self.assertEqual(tint.shape, (n, 4))
                    self.assertEqual(tint.dtype, np.uint8)
                    self.assertTrue((tint[:, 3] == 255).all())
                    self.assertTrue(((tint[:, :3] >= 64) & (tint[:, :3] <= 224)).all())
                for key in list(attr):
                    if key.startswith("_SPRITE_TINT"):
                        self.assertIn(attr.pop(key), used)
        self.assertEqual(count, 5)
        self.assertEqual(used, set(range(start, len(new["accessors"]))))
        self.assertEqual(len(used), 10)
        for mat in new["materials"]:
            extras = mat.get("extras", {})
            if "spriteTintSlot" in extras:
                del extras["spriteTintSlot"]
                if not extras:
                    del mat["extras"]
        for key in ("accessors", "bufferViews"):
            del new[key][len(old[key]) :]
        new["buffers"][0]["byteLength"] = old["buffers"][0]["byteLength"]
        self.assertEqual(new, old)
