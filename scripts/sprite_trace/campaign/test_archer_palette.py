"""Audit Archer garments, the open quiver and the assembled uniform bank."""

import os
import unittest
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image
from scripts.third_person.actors import Model, material_index
from trimesh import Trimesh

import archer_palette as cloth
import archer_quiver as gear
from fastbake import sprite_tint, tint_attribute
from restore_body import body, uniform_maps


class Garments(unittest.TestCase):
    def test_face_and_fingers_are_neutral(self):
        names = [
            "Head",
            "Head",
            "neck",
            "LeftCurl1",
            "RightHand",
            "LeftArm",
            "LeftUpLeg",
            "RightFoot",
            "Hips",
            "Spine",
            "LeftShoulder",
        ]
        xyz = np.array(
            [
                [0, 51, 2],
                [0, 55, 2],
                [0, 46, 2],
                [14, 26, 2],
                [-14, 30, 1],
                [9, 39, 2],
                [4, 21, 0],
                [-6, 3, 1],
                [0, 32, 1],
                [0, 36, 1],
                [0, 44, 2],
            ]
        )
        rgb = np.array([[52, 40, 30]] * len(names))
        rgb[[3, 4, 5, 6]] = [120, 160, 197]
        rgb[9] = [159, 100, 46]
        metal = np.array([5, 197, 6, 0, 0, 2, 7, 9, 10, 5, 9])
        labels = cloth.zones(names, xyz, rgb, metal)
        self.assertEqual(
            list(labels),
            [
                "skin",
                "helm",
                "skin",
                "skin",
                "skin",
                "sleeve",
                "hose",
                "boot",
                "coat",
                "trim",
                "hood",
            ],
        )
        for slot in range(6):
            tint = cloth.pigment(labels, slot)
            self.assertTrue((tint[labels == "skin"] == 1).all())
            self.assertTrue((tint >= 0.5).all() and (tint <= 1.75).all())
        with self.assertRaises(ValueError):
            cloth.pigment(labels, 6)

    def test_only_dye_the_two_cool_uniforms(self):
        color = Image.new("RGB", (4, 1), (57, 33, 26))
        zone = Image.fromarray(np.array([[0, 255, 255, 0]], "u1"))
        blank = Image.new("L", zone.size)
        masks = blank, zone, blank, blank
        neutral = color.copy()
        neutral.putpixel((2, 0), (120, 166, 218))
        for slot in range(6):
            dyed = cloth.dye(color, neutral, slot, masks)
            rgb = np.asarray(dyed)[0]
            np.testing.assert_array_equal(
                rgb[[0, 2, 3]], np.asarray(color)[0, [0, 2, 3]]
            )
            if slot in (0, 5):
                self.assertEqual(int(rgb[1].argmax()), 2 if slot == 0 else 1)
            else:
                self.assertEqual(dyed.tobytes(), color.tobytes())
        with self.assertRaises(ValueError):
            cloth.dye(color, neutral, -1, masks)


class Quiver(unittest.TestCase):
    def test_closed_components_and_unit_normals(self):
        v, n, c, f = gear.quiver()
        m = Trimesh(v, f, process=False)
        self.assertTrue(m.is_watertight and m.is_winding_consistent)
        parts = m.split(only_watertight=False)
        self.assertEqual(len(parts), 1 + 5 * (1 + 3))
        self.assertTrue(all(p.is_volume for p in parts))
        np.testing.assert_allclose(np.linalg.norm(n, axis=1), 1.0, atol=1.0e-6)
        self.assertTrue((c >= 0.0).all() and (c <= 1.0).all())
        self.assertGreater(m.area_faces.min(), 0.0)

    def test_recessed_interior_and_staggered_nocks(self):
        v, _, _, f = gear.case()
        # A triangle capping the ring would span the central opening.
        outer = v[f][v[f, 1].max(1) > 0.09]
        self.assertGreater(
            np.linalg.norm(outer[:, :, (0, 2)].mean(1), axis=1).min(), 0.039
        )
        rear = v[np.max(abs(v[:, (0, 2)]), axis=1) < 0.0001]
        np.testing.assert_allclose(np.sort(rear[:, 1]), [-0.190, -0.183])
        shafts = list(gear.arrows())[::4]
        np.testing.assert_allclose(
            [max(p[0][:, 1]) for p in shafts], 0.247 + 0.009 * np.arange(5)
        )
        for shaft, *_ in shafts:
            self.assertAlmostEqual(shaft[:, 1].min(), rear[:, 1].max())
            radial = np.linalg.norm(shaft[:, (0, 2)], axis=1)
            self.assertLess(radial.max(), 0.044)
            self.assertGreater(radial.min(), 0.027)


@unittest.skipUnless(
    os.getenv("ARCHER_RISE") and os.getenv("ARCHER_PALETTE"),
    "Set ARCHER_RISE and ARCHER_PALETTE to audit the exported uniforms",
)
class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before, cls.after = [
            Model(Path(os.environ[k])) for k in ("ARCHER_RISE", "ARCHER_PALETTE")
        ]

    def test_geometry_and_animation_are_preserved(self):
        a, b = self.before, self.after
        for key in ("nodes", "skins", "animations", "textures", "images", "extensions"):
            self.assertEqual(a.doc[key], b.doc[key], key)
        _, colors, _ = uniform_maps(a, "Archer")
        changed = {colors[i]["bufferView"] for i in [0, 5]}
        (node,) = [n for n in a.nodes if n.get("name") == "Quiver"]
        (mesh,) = a.doc["meshes"][node["mesh"]]["primitives"]
        for index in [mesh["indices"], *mesh["attributes"].values()]:
            changed.add(a.doc["accessors"][index]["bufferView"])
        for i in range(len(a.doc["bufferViews"])):
            self.assertEqual(a.view(i) == b.view(i), i not in changed, i)
        self.assertEqual(len(a.doc["accessors"]) + 6, len(b.doc["accessors"]))
        for i, rec in enumerate(a.doc["accessors"]):
            if rec["bufferView"] not in changed:
                self.assertEqual(rec, b.doc["accessors"][i])
        v = mesh["attributes"]["POSITION"]
        np.testing.assert_allclose(
            np.array([a.get(v).min(0), a.get(v).max(0)]),
            np.array([b.get(v).min(0), b.get(v).max(0)]),
            atol=1.0e-6,
        )

    def test_all_variants_render_their_own_sprite_palette(self):
        from carryfit import subset
        from scale_render import select_materials

        actor, d = subset(Path(os.environ["ARCHER_PALETTE"]), ())
        b = self.after
        with self.assertRaises(ValueError):
            uniform_maps(b, "Archer")
        for slot in [0, 5, 4, 3, 2, 1, 0]:
            m = material_index(b.doc, body(b), slot)
            select_materials(actor, d, slot)
            p = actor.a.meshes[0].primitives[0]
            self.assertEqual(p.material, m)
            tint = sprite_tint(actor, p.attributes, len(actor.v), material=p.material)
            expected = b.get(body(b)["attributes"][tint_attribute(slot or None)])
            self.assertEqual(expected.shape, (33762, 4))
            self.assertTrue((expected[:, 3] == 255).all())
            np.testing.assert_allclose(tint, expected[:, :3] / 128.0)
            self.assertGreater(np.count_nonzero(expected[:, :3] != 128), 40000)

    def test_finished_coats_and_protected_skin(self):
        a, b = self.before, self.after
        _, colors, _ = uniform_maps(a, "Archer")
        attrs = body(a)["attributes"]
        xyz = a.get(attrs["POSITION"]) * (57 / 1.78)
        uv = a.get(attrs["TEXCOORD_0"])
        j, w = a.get(attrs["JOINTS_0"]), a.get(attrs["WEIGHTS_0"])
        names = np.array([a.nodes[i]["name"] for i in a.skin["joints"]])
        joints = names[j[np.arange(len(w)), w.argmax(1)]]
        protected = (
            np.isin(joints, ["Head", "neck"])
            | np.char.startswith(joints, "LeftCurl")
            | np.char.startswith(joints, "RightCurl")
        )
        coat = (xyz[:, 1] > 26) & (xyz[:, 1] < 30) & (abs(xyz[:, 0]) < 6)

        def samples(model, record):
            with Image.open(BytesIO(model.view(record["bufferView"]))) as pic:
                x, y = (uv * pic.size).astype(int).T
                return np.asarray(pic)[y % pic.height, x % pic.width].astype(float)

        for slot in (0, 5):
            old = samples(a, colors[slot])
            new = samples(b, colors[slot])
            self.assertEqual(
                int(np.median(new[coat], axis=0).argmax()), 2 if slot == 0 else 1
            )
            self.assertLess(np.mean(abs(old[protected] - new[protected])), 2.0)
