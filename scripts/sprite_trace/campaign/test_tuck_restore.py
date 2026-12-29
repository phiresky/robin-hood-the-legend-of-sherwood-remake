"""Focused regressions for Tuck's robe, traced hands and weapon transitions."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

import tuck_restore as restore
import tuck_restore_hand as hand
import tuck_restore_ik as arms
import tuck_restore_playback as playback
import tuck_restore_sprites as sprites


class TuckControls(unittest.TestCase):
    def test_refuses_overwritten_source(self):
        with TemporaryDirectory() as td:
            src = Path(td) / "Friar Tuck.glb"
            src.write_bytes(b"untouched")
            dst = src.parent / "other" / src.name
            dst.parent.mkdir()
            dst.hardlink_to(src)
            for pair in [(src, dst), (src, src)]:
                with self.assertRaisesRegex(ValueError, "separate"):
                    restore.build(*pair)
            self.assertEqual(src.read_bytes(), b"untouched")

    def test_reassigns_sleeve_without_duplicate_influences(self):
        j = np.array([[3, 4, 0, 0], [4, 2, 3, 0], [3, 4, 0, 0], [3, 4, 0, 0]])
        v = np.array(
            [[0.4, 0.6, 0, 0], [0.5, 0.1, 0.4, 0], [0.5, 0.5, 0, 0], [0.6, 0.4, 0, 0]]
        )
        restore.sleeve(j, v, 3, 4, np.array([0, 5, 1.02, 3]))
        self.assertTrue(np.allclose(v.sum(1), 1))
        self.assertTrue(np.allclose((v * (j == 3)).sum(1), [1, 0, 0.5, 0]))
        self.assertTrue(np.allclose((v * (j == 4)).sum(1), [0, 0.9, 0.5, 1]))
        self.assertFalse(((j == 4).sum(1) > 1).any())

    def test_splits_uvs_but_welds_rigging(self):
        v = np.array(
            [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 0], [0, 1, 0], [0, 1, 1.0]]
        )
        a = SimpleNamespace(
            faces=np.arange(6).reshape(2, 3), transforms=lambda: None, skin=lambda w: v
        )
        points, split, faces, graph = hand.surface(a, 1)
        self.assertEqual(len(points), 4)
        self.assertEqual(split[0], split[3])
        self.assertEqual(len(faces), 2)
        self.assertEqual(graph.shape, (4, 4))

    def test_hidden_mace_does_not_add_finger_tracks(self):
        clips = []
        for name, loop in [("Rise", False), ("Held", True), ("Hidden", False)]:
            clips.append(
                {
                    "name": name,
                    "extras": {"loop": loop},
                    "channels": [],
                    "samplers": [{"input": 0}],
                }
            )
        doc = {"animations": clips, "accessors": [{"count": 3}], "bufferViews": []}
        binary = bytearray()
        times = {c["name"]: slice(2 * j, 2 * j + 2) for j, c in enumerate(clips)}
        values = np.arange(18, dtype="f").reshape(6, 3)
        visible = np.array([0, 1, 1, 1, 0, 0], bool)
        restore.write_track(doc, binary, 7, "translation", values, times, visible)
        result = np.frombuffer(binary, dtype="<f4").reshape(-1, 3)
        np.testing.assert_array_equal(result, values[[0, 1, 1, 2, 3, 2]])
        self.assertFalse(clips[-1]["channels"])

    def test_pose_arrays_are_frame_first(self):
        names = [
            s + joint
            for s in hand.SIDES
            for joint in ["Shoulder", "Arm", "ForeArm", "Hand"]
        ] + ["Mace"]
        bind = np.tile(np.eye(4), (len(names), 1, 1))
        world = np.tile(bind, (5, 1, 1, 1))
        world[:, 1, 0, 3] = np.arange(5)
        world[:, 5, 0, 3] = -np.arange(5)
        world[:, -1, :3, :3] = 0
        clip = SimpleNamespace(name="Idle", extras={"loop": True})
        a = SimpleNamespace(
            names={name: k for k, name in enumerate(names)},
            transforms=lambda: bind,
            a=SimpleNamespace(animations=[clip]),
        )
        with patch.object(arms, "supports", return_value=(None, None)):
            arr = arms.setup(a, world, {"Idle": slice(0, 5)}, 1)
        self.assertEqual(arr["sh"].shape, (5, 2, 3))
        np.testing.assert_array_equal(arr["sh"][:, 0, 0], np.arange(5))
        np.testing.assert_array_equal(arr["links"][-1], [4, 0])
        with patch.object(playback, "sample_tracks", return_value={}), patch.object(
            playback, "tracks_for", return_value={}
        ), patch.object(
            playback, "world_matrices", return_value=np.concatenate([world, world[:1]])
        ):
            parent, sh, links = playback.frames(a, 1, 1)
        self.assertEqual(parent.shape, (5, 2, 3, 3))
        np.testing.assert_array_equal(sh, arr["sh"])
        np.testing.assert_array_equal(links[-1], [4, 0, 0])


class TuckViews(unittest.TestCase):
    def views(self, points):
        for camera in sprites.P:
            rgb = np.zeros((80, 80, 3), dtype=np.uint8)
            offset = np.array([-40, -55])
            for point in points:
                x, y = np.rint(camera @ point - offset).astype(int)
                rgb[y - 1 : y + 2, x - 1 : x + 2] = [235, 180, 118]
            yield offset, rgb, rgb[:, :, 0] > 0

    def test_hand_triangulation_excludes_interior(self):
        points = np.array([[-14, 21, 3], [14, 20, 4]])
        planes = np.concatenate([np.eye(3), -np.eye(3)])
        hull = np.tile(np.array([9, 40, 9, 9, 0, 9]), (2, 1))
        scene = np.vstack([points, [0, 20, 0]])
        centers, direction, support = sprites.localize(
            list(self.views(scene)), points + 1, hull, planes
        )
        np.testing.assert_allclose(centers[:, :3], points, atol=0.4)
        np.testing.assert_array_equal(centers[:, 3], 1.0)
        self.assertEqual(direction.shape, (96, 3))
        self.assertEqual(support.shape, (96,))
        self.assertTrue(np.isfinite(support).all())

    def test_unseen_hands_have_zero_confidence(self):
        centers, _, _ = sprites.localize(
            list(self.views([])), np.zeros((2, 3)), None, None
        )
        self.assertFalse(np.any(centers))


if __name__ == "__main__":
    unittest.main()
