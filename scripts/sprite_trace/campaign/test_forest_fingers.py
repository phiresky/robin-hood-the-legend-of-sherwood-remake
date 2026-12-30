"""Motion, material and attachment checks for the articulated forest preview."""

import json
import os
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw
from scipy.spatial.transform import Rotation

import forest_fingers as fingers
import forest_gestures as gestures
import forest_purse as purse
import wrist_atlas
from carryfit import subset
from forest_bow_restore import hand_surface
from forest_wait import STUDS
from guard_restore_playback import midpoint, read_tracks
from halberd import prop_scale
from hand_intersections import HandClearance, hand_mask
from mesh_contacts import first_pair, first_self_pair
from skin import skin_batch, skin_rows
from sprite_clock import game_keys
from stock_playback import world_matrices


def subdivide(tracks, modes, levels):
    """Sample the exported glTF curves between keys, including stepped props."""
    for _ in range(levels):
        refined = {}
        for k, values in tracks.items():
            extra = midpoint(values, k[1] == "rotation", modes[k])
            out = np.empty((2 * len(values) - 1, values.shape[1]))
            out[::2] = values
            out[1::2] = extra
            refined[k] = out
        tracks = refined
    return tracks


class GestureTests(unittest.TestCase):
    def test_every_stowed_pose_has_a_gesture(self):
        params = json.loads(
            Path(gestures.__file__).with_name("forest_stow.json").read_bytes()
        )
        required = {k for layout in params["clips"].values() for k in layout["keys"]}
        self.assertEqual(required, set(gestures.poses()))
        for side, fit in fingers.FIT.items():
            axes = np.array(fit["handAxes"])
            np.testing.assert_allclose(axes.T @ axes, np.eye(3), atol=1.0e-7)
            self.assertAlmostEqual(np.linalg.det(axes), 1.0)
            for key in ("pivots", "bendDegrees"):
                self.assertEqual(np.shape(fit[key]), (len(fingers.CHAINS), 3), side)

    def test_drop_visible_only_until_transfer(self):
        p = np.arange(0.0, 6.01, 0.25)
        center = np.tile([-0.69, 32.83, 24.37], (len(p), 1))
        rotation = np.tile(np.eye(3), (len(p), 1, 1))
        for name, keys in ((purse.PAY, [2, 3, 4]), (purse.THROW, [2, 3])):
            xyz, basis, visible = purse.trajectory(
                name, p, center.copy(), rotation.copy()
            )
            self.assertEqual(np.where(visible[::4])[0].tolist(), keys)
            np.testing.assert_allclose(np.linalg.det(basis), 1.0)
            if name == purse.PAY:
                np.testing.assert_allclose(xyz[16], [-0.12, 25.68, 23.28], atol=0.02)
                self.assertTrue(np.all(np.diff(xyz[12:20, 1]) < 0.0))
        for m, c in purse.pouch():
            self.assertTrue(m.is_watertight)
            self.assertTrue(m.is_winding_consistent)
            self.assertTrue(np.all(np.isfinite(c)))


@unittest.skipUnless(
    os.environ.get("FOREST_FINGERS"), "Set FOREST_FINGERS to test an articulated GLB"
)
class ExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.actor, cls.doc = subset(Path(os.environ["FOREST_FINGERS"]), ())
        cls.clips = {c["name"]: c for c in cls.doc["animations"]}

    def test_bind_and_finger_rig(self):
        a = self.actor
        bind = a.transforms()
        np.testing.assert_allclose(a.skin(bind), a.v, atol=2.0e-6)
        np.testing.assert_allclose(a.w.sum(1), 1.0, atol=1.0e-6)
        for side in fingers.FIT:
            slots = [a.names[side + "Curl1"]]
            for part, parent in zip(fingers.CHAINS, fingers.PARENTS, strict=True):
                node = a.names[side + "Curl" + part]
                self.assertIn(node, a.nodes[slots[parent]].children)
                slot = a.ids.index(node)
                self.assertTrue(np.any(a.w[a.j == slot] > 0.1))
                np.testing.assert_allclose(
                    bind[node] @ a.inv[slot], np.eye(4), atol=1.0e-6
                )
                slots.append(node)

    def test_nock_measurement_includes_fingertips(self):
        a = self.actor
        mask = hand_mask(a, "Right")
        for suffix in fingers.CHAINS:
            slot = a.ids.index(a.names["RightCurl" + suffix])
            self.assertTrue(np.any((a.j[mask] == slot) & (a.w[mask] > 0.25)))
        clip = self.clips["TransitionLoadingBow"]
        times, tr, _ = read_tracks(a, clip)
        keys = game_keys(clip["extras"], times)[:-1]
        world = world_matrices(a, {k: v[keys] for k, v in tr.items()})
        actual = hand_surface(a, world, 1)
        expected = np.stack([a.skin(m)[mask] for m in world])
        np.testing.assert_allclose(actual, expected, atol=1e-6)

    def test_punch(self):
        a = self.actor
        clip = self.clips["Hitting"]
        times, tracks, modes = read_tracks(a, clip)
        keys = game_keys(clip["extras"], times)
        fist = np.deg2rad(fingers.FIT["Right"]["fistDegrees"])
        expected = fist @ fingers.bend_axes(a, "Right").T
        for part, angle in zip(fingers.CHAINS, expected, strict=True):
            curve = tracks["RightCurl" + part, "rotation"]
            values = Rotation.from_quat(curve[keys]).as_rotvec()
            np.testing.assert_allclose(values[0], values[-1], atol=1e-6)
            for key in (3, 4, 5):
                np.testing.assert_allclose(values[key], angle, atol=1e-6)

        world = world_matrices(a, subdivide(tracks, modes, 2))
        for side in fingers.FIT:
            glove = HandClearance(a, side)
            patch = fingers.Surface.weld(a.v[glove.vertices], glove.glove)
            rows = skin_rows(a, glove.vertices[patch.first])
            skin = skin_batch(rows, world[:, a.ids] @ a.inv) * 100
            for index, v in enumerate(skin):
                self.assertIsNone(first_self_pair(v, patch.faces), (side, index))

    def test_release(self):
        a = self.actor
        px = prop_scale(a, "RobinHood")
        hand = HandClearance(a, "Right", forearm=True)
        rows = skin_rows(a, hand.vertices)
        n = a.names["Purse"]
        bag = a.a.meshes[a.nodes[n].mesh].primitives[0]
        v = a.get(bag.attributes.POSITION)
        f = a.get(bag.indices).reshape(-1, 3)
        self.assertEqual(a.nodes[n].scale, [0.0, 0.0, 0.0])
        for name, visible in ((purse.THROW, [2, 3]), (purse.PAY, [2, 3, 4])):
            clip = self.clips[name]
            times, tracks, modes = read_tracks(a, clip)
            self.assertEqual(modes["Purse", "scale"], "STEP")
            keys = game_keys(clip["extras"], times)
            self.assertEqual(
                np.flatnonzero(tracks["Purse", "scale"][keys, 0]).tolist(), visible
            )
            tracks = subdivide(tracks, modes, 3)
            shown = tracks["Purse", "scale"][:, 0] > 0
            world = world_matrices(a, {k: x[shown] for k, x in tracks.items()})
            skin = skin_batch(rows, world[:, a.ids] @ a.inv) * px
            for index, m in enumerate(world[:, n]):
                packed = (v @ m[:3, :3].T + m[:3, 3]) * px
                self.assertIsNone(
                    first_pair(packed, f, m[:3, :3], skin[index], hand.glove),
                    (name, index),
                )

    @unittest.skipUnless(
        os.environ.get("FOREST_BASE"),
        "Set FOREST_BASE to compare the original forest body",
    )
    def test_unchanged_actor(self):
        a, doc = subset(Path(os.environ["FOREST_BASE"]), ())
        b = self.actor
        before = doc["meshes"][0]["primitives"][0]["attributes"]
        after = self.doc["meshes"][0]["primitives"][0]["attributes"]
        retained = (a.v == b.v[: len(a.v)]).all(1)
        for _, vertex, _ in STUDS:
            self.assertTrue(retained[vertex])
        # Every changed vertex used by the source mesh was part of a hand.
        removed = np.flatnonzero(~retained)
        used = np.intersect1d(removed, np.unique(a.faces))
        bind = a.transforms()
        dist = [
            np.linalg.norm(a.v[used] - bind[a.names[s + "Hand"], :3, 3], axis=1)
            for s in fingers.FIT
        ]
        self.assertLess(float(np.min(dist, axis=0).max()), 0.25)
        for attr, key in before.items():
            np.testing.assert_array_equal(
                a.get(key)[retained], b.get(after[attr])[: len(a.v)][retained]
            )
        clips = {c["name"]: c for c in doc["animations"]}
        self.assertEqual(list(clips), list(self.clips))
        for name, clip in clips.items():
            other = self.clips[name]
            self.assertEqual(clip["extras"], other["extras"])
            times, tr, modes = read_tracks(a, clip)
            revised, curves, new_modes = read_tracks(b, other)
            np.testing.assert_array_equal(times, revised)
            for key, values in tr.items():
                self.assertEqual(modes[key], new_modes[key])
                np.testing.assert_array_equal(values, curves[key])
        mask = Image.new("L", a.pic.size)
        ink = ImageDraw.Draw(mask)
        triangles = a.faces[retained[a.faces].all(1)]
        for uv in (a.uv[triangles] * a.pic.size).reshape(-1, 6).tolist():
            ink.polygon(uv, fill=255)
        for src, dst in zip(
            wrist_atlas.sources(a), wrist_atlas.sources(b), strict=True
        ):
            diff = ImageChops.difference(a._texture(src), b._texture(dst))
            diff.paste((0, 0, 0), (0, 0, *mask.size), ImageChops.invert(mask))
            self.assertIsNone(diff.getbbox(), (src, dst))
