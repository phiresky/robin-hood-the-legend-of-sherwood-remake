"""Verify the town scabbard in the textured GLB."""

import os
import unittest
from pathlib import Path

import numpy as np
from scripts.third_person.actors import Model

from mesh_contacts import first_pair
from test_sword_surface import check_uv
from town_case import SEAT, build


@unittest.skipUnless(os.getenv("TOWN_CASE"), "Set TOWN_CASE to the fitted bank")
class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = Path(os.environ["TOWN_CASE"])
        cls.bank = Model(cls.path)
        cls.models = {
            n["name"]: cls.bank.doc["meshes"][n["mesh"]]["primitives"][0]
            for n in cls.bank.nodes
            if "mesh" in n
        }

    def test_slide(self):
        def geometry(name):
            part = self.models[name]
            verts = self.bank.get(part["attributes"]["POSITION"])
            tri = self.bank.get(part["indices"]).reshape(-1, 3)
            return verts, tri

        blade, f = geometry("Sword")
        case, g = geometry("Scabbard")
        attrs = self.models["Scabbard"]["attributes"]
        check_uv(self.bank.get(attrs["TEXCOORD_0"]), g)
        self.assertAlmostEqual(
            float(np.linalg.norm(self.bank.get(attrs["NORMAL"]), axis=1).min()),
            1,
            places=5,
        )
        for hilt in np.linspace(SEAT, 0.84, 121):
            moving = blade * [-1, -1, 1] + [0, hilt, 0]
            self.assertIsNone(first_pair(moving, f, np.eye(3), case, g), hilt)

    def test_keeps_input(self):
        with self.assertRaisesRegex(ValueError, "intact"):
            build(self.path, self.path)

    @unittest.skipUnless(
        os.getenv("TOWN_SOURCE"), "Set TOWN_SOURCE for the previous rig"
    )
    def test_only_case_and_marker(self):
        old = Model(Path(os.environ["TOWN_SOURCE"]))
        new = self.bank

        def compare(before, after):
            x = old.doc["accessors"][before].copy()
            y = new.doc["accessors"][after].copy()
            self.assertEqual(
                old.view(x.pop("bufferView")), new.view(y.pop("bufferView"))
            )
            self.assertEqual(x, y)

        self.assertEqual(new.nodes[:-1], old.nodes)
        self.assertEqual(
            new.nodes[-1], {"name": "SpriteOrigin", "extras": {"spriteOrigin": True}}
        )
        self.assertEqual(new.doc["materials"], old.doc["materials"])
        for x, y in zip(old.doc["images"], new.doc["images"], strict=True):
            self.assertEqual(old.view(x["bufferView"]), new.view(y["bufferView"]))
        for x, y in zip(old.doc["animations"], new.doc["animations"], strict=True):
            self.assertEqual(x["name"], y["name"])
            self.assertEqual(x["channels"], y["channels"])
            self.assertEqual(x["extras"], y["extras"])
            for p, q in zip(x["samplers"], y["samplers"], strict=True):
                self.assertEqual(p.get("interpolation"), q.get("interpolation"))
                for key in ("input", "output"):
                    compare(p[key], q[key])
        for node in old.nodes:
            if "mesh" not in node or node["name"] == "Scabbard":
                continue
            mesh = node["mesh"]
            for x, y in zip(
                old.doc["meshes"][mesh]["primitives"],
                new.doc["meshes"][mesh]["primitives"],
                strict=True,
            ):
                for key, index in x["attributes"].items():
                    compare(index, y["attributes"][key])
                compare(x["indices"], y["indices"])
