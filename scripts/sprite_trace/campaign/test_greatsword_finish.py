"""Check both the physical material masks and the distant sprite palette."""

import os
import unittest
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image
from scripts.third_person.actors import Model, material_index

import greatsword_finish as plate
from fastbake import tint_attribute
from restore_body import body


class Finish(unittest.TestCase):
    def test_only_metal_replaces_uniform_color(self):
        own = Image.new("RGB", (4, 1), (93, 68, 31))
        steel = Image.new("RGB", (4, 1), (54, 54, 54))
        metal = Image.fromarray(np.array([[0, 118, 160, 255]], dtype="u1"))
        a = np.asarray(plate.finish(own, steel, metal, 1))[0]
        np.testing.assert_array_equal(a[:2], np.asarray(own)[0, :2])
        self.assertGreater(a[3, 0], 95)
        self.assertGreater(a[2, 2], a[1, 2])
        self.assertLess(a[2, 2], a[3, 2])
        np.testing.assert_array_equal(
            a[3], np.asarray(plate.finish(steel, steel, metal, 0))[0, 3]
        )
        brass = plate.finish(own, steel, metal, 5).getpixel((3, 0))
        self.assertGreater(brass[0], brass[1])
        self.assertGreater(brass[1], brass[2])
        for bad in (-1, 4, 6):
            with self.assertRaises(ValueError):
                plate.finish(own, steel, metal, bad)

    def test_only_black_fabric_gets_charcoal_trim(self):
        own = Image.new("RGB", (3, 1), (225, 212, 190))
        metal = Image.fromarray(np.array([[0, 0, 255]], "u1"))
        hem = Image.fromarray(np.array([[0, 255, 255]], "u1"))
        dyed = plate.finish(own, own, metal, 4, hem)
        self.assertEqual(dyed.getpixel((0, 0)), own.getpixel((0, 0)))
        self.assertLess(max(dyed.getpixel((1, 0))), 75)
        self.assertGreater(min(dyed.getpixel((2, 0))), 150)
        for i in (0, 1, 2, 3, 5):
            self.assertEqual(
                plate.finish(own, own, metal, i, hem).getpixel((1, 0)),
                own.getpixel((1, 0)),
            )

    def test_boundary_skin_and_bilateral_weights(self):
        names = [
            "Head",
            "neck",
            "RightHand",
            "LeftCurlThumb",
            "LeftLeg",
            "RightLeg",
            "LeftArm",
            "RightArm",
            "Spine01",
            "Hips",
        ]
        xyz = np.zeros((len(names), 3))
        xyz[:, 1] = [53, 48, 36, 23, 11, 11, 39, 39, 45, 22]
        tags = plate.regions(
            names, xyz, np.asarray([0, 105, 250, 0, 233, 238, 226, 217, 5, 0])
        )
        self.assertEqual(list(tags[:4]), ["neutral"] * 4)
        self.assertEqual(
            list(tags[4:]), ["shins", "shins", "arms", "arms", "collar", "hem"]
        )
        for slot in range(6):
            val = plate.gain(tags, slot)
            self.assertTrue((val[:4] == 1).all())
            np.testing.assert_array_equal(val[4:8:2], val[5:8:2])
        with self.assertRaises(ValueError):
            plate.gain(tags, 6)


@unittest.skipUnless(
    os.getenv("GREAT_RISE") and os.getenv("GREAT_FINISH"),
    "Set GREAT_RISE and GREAT_FINISH to audit exported uniforms",
)
class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before, cls.after = [
            Model(Path(os.environ[k])) for k in ("GREAT_RISE", "GREAT_FINISH")
        ]

    def test_motion_and_geometry_bytes(self):
        a, b = self.before, self.after
        for key in ("nodes", "skins", "animations", "textures", "images", "extensions"):
            self.assertEqual(a.doc[key], b.doc[key], key)
        _, colors, _ = plate.uniform_maps(a)
        edited = {image["bufferView"] for image in colors}
        for i in range(len(a.doc["bufferViews"])):
            self.assertEqual(a.view(i) == b.view(i), i not in edited, i)
        old = a.doc["accessors"]
        self.assertEqual(old, b.doc["accessors"][: len(old)])
        self.assertEqual(len(b.doc["accessors"]), len(old) + 6)

    def test_selection_for_each_uniform(self):
        a, b = self.before, self.after
        with self.assertRaises(ValueError):
            plate.uniform_maps(b)
        for slot in range(6):
            m = material_index(b.doc, body(b), slot)
            self.assertEqual(m, material_index(a.doc, body(a), slot))
            s = b.doc["materials"][m].get("extras", {}).get("spriteTintSlot")
            self.assertEqual(s, slot or None)
            v = b.get(body(b)["attributes"][tint_attribute(s)])
            self.assertEqual(v.shape, (33946, 4))
            self.assertTrue((v[:, 3] == 255).all())
            self.assertGreaterEqual(v[:, :3].min(), 64)
            self.assertLessEqual(v[:, :3].max(), 224)

    def test_steel_is_shared_and_the_cloth_stays_distinct(self):
        _, colors, surface = plate.uniform_maps(self.before)
        uv = self.before.get(body(self.before)["attributes"]["TEXCOORD_0"])

        def rgb(model, record):
            with Image.open(BytesIO(model.view(record["bufferView"]))) as pic:
                u, v = (uv * pic.size).astype(int).T
                return np.asarray(pic)[v % pic.height, u % pic.width].astype(float)

        field = rgb(self.after, surface)[:, 2]
        metal = field > 222
        self.assertGreater(metal.sum(), 12000)
        images = [rgb(self.after, rec) for rec in colors]
        base = images[0]
        self.assertGreater(
            base[metal].mean(), rgb(self.before, colors[0])[metal].mean() + 22
        )
        for plate_color in images[1:3]:
            self.assertLess(np.abs(plate_color[metal] - base[metal]).mean(), 5)
        # Sample colored cloth at the shoulders. B04 has a separately dyed lower hem.
        top = self.before.get(body(self.before)["attributes"]["POSITION"])[:, 1] > 1.28
        cloth = top & (field < 33)
        self.assertGreater(cloth.sum(), 600)
        for old, new in zip(colors, images, strict=True):
            raw = rgb(self.before, old)
            self.assertLess(np.abs(new[cloth] - raw[cloth]).mean(), 5)
        for i, current in enumerate(images):
            for other in images[:i]:
                self.assertGreater(np.abs(current[cloth] - other[cloth]).mean(), 15)


if __name__ == "__main__":
    unittest.main()
