"""Exercise clean body transfer independently of a campaign install."""

import tempfile
import unittest
from pathlib import Path

import numpy as np

from merge_poses import write_glb
from restore_body import VARIANTS, Model, build


def model(path, *, x, texture, shared=False, lining=False, u=0.5):
    binary = bytearray()
    views = []
    attrs = []

    def block(b):
        views.append({"buffer": 0, "byteOffset": len(binary), "byteLength": len(b)})
        binary.extend(b)
        binary.extend(bytes(-len(binary) % 4))
        return len(views) - 1

    def attr(value, kind, component=5126):
        data = np.asarray(
            value, dtype={5126: "<f4", 5123: "<u2", 5120: "i1"}[component]
        )
        attrs.append(
            {
                "bufferView": block(data.tobytes()),
                "type": kind,
                "count": len(data),
                "componentType": component,
            }
        )
        return len(attrs) - 1

    positions = [[x, 1, 0], [x, 2, 0], [x, 3, 0]]
    if lining:
        positions.append([-2, 4, 0])
    count = len(positions)
    prim = {
        "attributes": {
            "POSITION": attr(positions, "VEC3"),
            "NORMAL": attr([[1, 0, 0]] * count, "VEC3"),
            "TANGENT": attr([[127, 0, 0, 127]] * count, "VEC4", 5120),
            "TEXCOORD_0": attr([[u, 0]] * count, "VEC2"),
        },
        "indices": attr([0, 1, 2], "SCALAR", 5123),
        "material": 0,
    }
    attrs[0].update(min=[x, 1, 0], max=[x, 3, 0])
    attrs[2].update(normalized=True, min=[127, 0, 0, 127], max=[127, 0, 0, 127])
    doc = {
        "buffers": [{}],
        "accessors": attrs,
        "bufferViews": views,
        "nodes": [{"skin": 0, "mesh": 0}, {"name": "Head"}],
        "skins": [{"joints": [1], "inverseBindMatrices": attr([np.eye(4)], "MAT4")}],
        "meshes": [{"primitives": [prim]}],
        "images": [],
        "textures": [],
        "materials": [],
        "animations": [
            {
                "name": "Breathe",
                "samplers": [
                    {"input": attr([0], "SCALAR"), "output": attr([[x, 0, 0]], "VEC3")}
                ],
            }
        ],
    }
    if shared:
        doc["extensions"] = {
            VARIANTS: {"variants": [{"name": n} for n in ("Guard00", "Guard01")]}
        }
        prim["extensions"] = {
            VARIANTS: {"mappings": [{"material": i, "variants": [i]} for i in range(2)]}
        }
    for i in range(1 + shared):
        doc["materials"].append(
            {"pbrMetallicRoughness": {"baseColorTexture": {"index": i}}}
        )
        doc["textures"].append({"source": i})
        doc["images"].append({"mimeType": "image/jpeg", "bufferView": block(texture)})
    write_glb(path, doc, binary)
    return path


class RestoreBodyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.src = self.root / "source"
        self.src.mkdir()
        self.clean = model(self.src / "Guard00.glb", x=2, texture=b"blue jacket")
        self.fit = model(self.root / "Guard00.glb", x=1, texture=b"sprite")
        self.out = self.root / "out.glb"

    def test_surface_and_animation_come_from_different_sources(self):
        build(self.fit, self.src, self.out)
        m = Model(self.out)
        np.testing.assert_array_equal(m.get(0)[:, 0], [2, 2, 2])
        self.assertEqual(m.doc["accessors"][0]["max"], [2, 3, 0])
        self.assertEqual(m.view(m.doc["images"][0]["bufferView"]), b"blue jacket")
        self.assertNotIn(b"sprite", bytes(m.data))
        self.assertEqual(
            m.get(m.doc["animations"][0]["samplers"][0]["output"])[0, 0], 1
        )
        self.assertTrue(all(v["byteOffset"] % 4 == 0 for v in m.doc["bufferViews"]))

    def test_lining_extends_bounds_unless_whole_skin_is_restored(self):
        model(self.fit, x=1, texture=b"new", lining=True)
        build(self.fit, self.src, self.out)
        m = Model(self.out)
        self.assertEqual(m.doc["accessors"][0]["min"], [-2, 1, 0])
        self.assertEqual(m.doc["accessors"][0]["max"], [2, 4, 0])
        build(self.fit, self.src, self.out, original_skin=True)
        self.assertEqual(len(Model(self.out).get(0)), 3)

    def test_uniform_materials(self):
        shared = model(self.root / "Guard.glb", x=1, texture=b"sprite", shared=True)
        model(self.src / "Guard01.glb", x=2, texture=b"red")
        build(shared, self.src, self.out)
        m = Model(self.out)
        self.assertEqual(
            [bytes(m.view(i["bufferView"])) for i in m.doc["images"]],
            [b"blue jacket", b"red"],
        )

    def test_uv_mismatch_and_input_alias_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "separate output"):
            build(self.fit, self.src, self.clean)
        self.out.hardlink_to(self.fit)
        with self.assertRaisesRegex(ValueError, "separate output"):
            build(self.fit, self.src, self.out)
        self.out.unlink()
        model(self.fit, x=1, texture=b"new", u=0.4)
        with self.assertRaisesRegex(ValueError, "UV"):
            build(self.fit, self.src, self.out)
        self.assertFalse(self.out.exists())
