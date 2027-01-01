"""Audit sprite-only Archer settings against the full-size GLB."""

import os
import unittest
from pathlib import Path

import numpy as np
from scripts.third_person.actors import Model

import archer_pixels as pixels
import archer_shoot as aim
import archer_stave as stave
from archer_contacts import LOAD, SHOT, UNLOAD
from carryfit import subset
from sprite_props import bow_projector
from test_archer_shoot import frames


@unittest.skipUnless(
    os.getenv("ARCHER_PIXELS"), "Set ARCHER_PIXELS to the exported bank"
)
class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = Path(os.environ["ARCHER_PIXELS"])

    @unittest.skipUnless(os.getenv("ARCHER_LOAD"), "Set ARCHER_LOAD for comparison")
    def test_only_sprite_parameters_appended(self):
        old = Model(Path(os.environ["ARCHER_LOAD"]))
        new = Model(self.path)
        self.assertEqual(new.data[: len(old.data)], old.data)
        doc = new.doc
        ids = {n.get("name"): i for i, n in enumerate(new.nodes)}
        for part, (radius, rgb) in pixels.PARTS.items():
            (pr,) = doc["meshes"][new.nodes[ids[part]]["mesh"]]["primitives"]
            material = doc["materials"][pr["material"]]
            self.assertAlmostEqual(
                material["extras"].pop("spriteOutset") * 57 / 1.78, radius
            )
            if not material["extras"]:
                del material["extras"]
            tint = new.get(pr["attributes"].pop("_SPRITE_TINT"))
            self.assertTrue(np.all(tint == [*rgb, 255]), part)
        doc["asset"]["extras"].pop("spriteBow")
        view = doc["asset"]["extras"].pop("spriteView")
        self.assertEqual(view["camera"], [33.625, 0, 0, 1, 1, 2])
        self.assertEqual(view["light"], [-45, 46, 0.28, 0.9])
        doc["buffers"][0]["byteLength"] = len(old.data)
        for key in ("accessors", "bufferViews"):
            self.assertEqual(len(doc[key]) - len(old.doc[key]), len(pixels.PARTS))
            del doc[key][len(old.doc[key]) :]
        # All full-size materials, textures, animation keys, skin and geometry.
        self.assertEqual(old.doc, doc)

    def test_sprite_strings_track_both_tips_and_keep_nock(self):
        names = (LOAD, UNLOAD, aim.AIM, SHOT, SHOT + aim.HIGH, SHOT + aim.LOW)
        actor, doc = subset(self.path, names)
        clips = {c["name"]: c for c in doc["animations"]}
        apply = bow_projector(actor)
        for name in names:
            _, world, _ = frames(actor, clips[name], 1)
            world = world.astype("f")
            before = np.concatenate((world[:, actor.ids] @ actor.inv, world), axis=1)
            after = np.stack([apply(matrix) for matrix in before])
            for sign, part in stave.ENDS:
                index = actor.ids.index(actor.names[stave.joint(sign, 6)])
                tip = after[:, index] @ [0, sign * stave.TIP, -stave.DEPTH, 1]
                end = len(actor.ids) + actor.names[part]
                np.testing.assert_allclose(
                    after[:, end, :3, 3], tip[:, :3], atol=2e-6, rtol=0, err_msg=name
                )
                np.testing.assert_allclose(
                    after[:, end] @ [0, 1.78, 0, 1],
                    before[:, end] @ [0, 1.78, 0, 1],
                    atol=2e-6,
                    rtol=0,
                    err_msg=name,
                )

    def test_reject_duplicate_adjustment(self):
        with self.assertRaisesRegex(ValueError, "already"):
            pixels.build(self.path, self.path.with_suffix(".duplicate.glb"))
        with self.assertRaisesRegex(ValueError, "intact"):
            pixels.build(self.path, self.path)
