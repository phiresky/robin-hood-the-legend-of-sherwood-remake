"""Check the relocated plume, both hat seams and the hooded poses."""

import os
import unittest
from pathlib import Path

import numpy as np
from scripts.third_person.actors import Model

from carryfit import subset
from guard_restore_playback import read_tracks
from halberd import prop_scale
from mesh_contacts import first_pair
from skin import skin_frames, skin_rows
from sling_clearance import prop
from stock_playback import world_matrices
from town_feather import PX, build, select


@unittest.skipUnless(os.getenv("TOWN_FEATHER"), "Set TOWN_FEATHER to the finished bank")
class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = Path(os.environ["TOWN_FEATHER"])
        cls.actor, cls.doc = subset(cls.path, ())
        pr = cls.actor.a.meshes[0].primitives[0]
        cls.tint = cls.actor.get(pr.attributes._SPRITE_TINT)
        cls.red = cls.tint[:, 0] > 128

    def test_only_the_right_feather_is_red(self):
        a = self.actor
        self.assertAlmostEqual(prop_scale(a, "RobinTown"), PX, places=4)
        head = a.transforms()[a.names["Head"]]
        local = (a.skin(a.transforms()) - head[:3, 3]) * PX
        feather = local[self.red]
        self.assertGreater(len(feather), 600)
        self.assertTrue((feather[:, 0] < -2.0).all())
        self.assertTrue((feather[:, 1] > 9.0).all())
        np.testing.assert_array_equal(self.tint[~self.red, :3], 128)
        np.testing.assert_array_equal(self.tint[:, 3], 255)
        self.assertTrue((a.j[a.w == 0] == 0).all())
        with self.assertRaisesRegex(ValueError, "intact"):
            build(self.path, self.path)

    def test_closed_seams(self):
        a = self.actor
        # Both sides of every edge, including UV cuts, must meet in bind
        # space and follow the same bones while the hood is moving.
        _, rev = np.unique(a.v, axis=0, return_inverse=True)
        tri = rev[a.faces]
        edge = np.vstack([tri[:, [i, (i + 1) % 3]] for i in range(3)])
        ordered = np.lexsort((np.max(edge, axis=1), np.min(edge, axis=1)))
        directed = edge[ordered].reshape(-1, 2, 2)
        np.testing.assert_array_equal(directed[:, 0], directed[:, 1, ::-1])
        ids = np.argsort(rev)
        same = np.flatnonzero(np.diff(rev[ids]) == 0)
        use = same[a.v[ids[same], 1] > 1.63]
        for prop0 in (a.w, a.j):
            np.testing.assert_array_equal(prop0[ids[use]], prop0[ids[use + 1]])

    def test_clear_of_the_hood(self):
        a = self.actor
        hood = a.names["Town hood"]
        used = np.flatnonzero(self.red)
        tri = np.searchsorted(used, a.faces[self.red[a.faces].all(1)])
        rows = skin_rows(a, used)
        count = 0
        for c in self.doc["animations"]:
            if not any(
                ch["target"] == {"node": hood, "path": "scale"} for ch in c["channels"]
            ):
                continue
            _, tracks, _ = read_tracks(a, c)
            on = tracks["Town hood", "scale"].any(1)
            if not on.any():
                continue
            world = world_matrices(a, {key: v[on] for key, v in tracks.items()})
            for k, (frame, plume) in enumerate(
                zip(world, skin_frames(a, world, PX, rows), strict=True)
            ):
                v, f = prop(a, frame, "Town hood", PX)
                self.assertIsNone(
                    first_pair(plume, tri, np.eye(3), v, f), (c["name"], k)
                )
                count += 1
        self.assertEqual(count, 431)

    @unittest.skipUnless(os.getenv("TOWN_STANCE"), "Set TOWN_STANCE to the input bank")
    def test_preserves_body_and_animation(self):
        src = Model(Path(os.environ["TOWN_STANCE"]))
        dst = Model(self.path)
        part = src.doc["meshes"][0]["primitives"][0]
        ids = part["attributes"]
        faces = src.get(part["indices"]).reshape(-1, 3)
        mask, _ = select(src.get(ids["POSITION"]), faces)
        copy = np.unique(faces[mask])
        revised = dst.doc["meshes"][0]["primitives"][0]["attributes"]
        for key in ("POSITION", "NORMAL", "TEXCOORD_0"):
            np.testing.assert_array_equal(
                src.get(ids[key])[copy], dst.get(revised[key])[: len(copy)]
            )
        tip = self.actor.names["head_end"]
        for a, b in zip(src.doc["animations"], dst.doc["animations"], strict=True):
            for key in ("name", "extras", "channels"):
                self.assertEqual(a[key], b[key])
            for ch in a["channels"]:
                i = ch["sampler"]
                for key in ("input", "output"):
                    if key == "output" and ch["target"] == {
                        "node": tip,
                        "path": "translation",
                    }:
                        continue
                    np.testing.assert_array_equal(
                        src.get(a["samplers"][i][key]), dst.get(b["samplers"][i][key])
                    )
