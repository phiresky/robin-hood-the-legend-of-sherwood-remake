"""Exercise the sling over Robin's walk, run, stair and turn clocks."""

import os
import unittest
from pathlib import Path

import numpy as np

import forest_pack as motion
from carryfit import subset
from forest_bow_path import DEPTH, HALF
from guard_restore_playback import read_tracks
from halberd import prop_scale
from hand_intersections import HandClearance
from skin import skin_frames
from sprite_clock import game_keys
from stock_playback import sample_tracks, world_matrices
from test_forest_relax import check_equipment, winding


class Paths(unittest.TestCase):
    def test_cadence(self):
        curves = motion.motions(motion.controls())
        self.assertEqual(curves.keys(), motion.COUNTS.keys())
        for name, count in motion.COUNTS.items():
            ticks = motion.samples(name)
            self.assertEqual(len(ticks), count + 1)
            values = curves[name]
            self.assertEqual(values.shape, (ticks[-1] + 1, 30))
            np.testing.assert_array_equal(
                values[-1], values[0 if name in motion.LOOPS else -2]
            )

    def test_walk_variants_revisit_the_same_poses(self):
        curves = motion.motions(motion.controls())
        walk = curves[motion.WALK]
        for name, keys in motion.WALK_POSES.items():
            np.testing.assert_array_equal(
                curves[name][motion.samples(name)[:-1]], walk[np.array(keys) * 4]
            )
        np.testing.assert_array_equal(
            curves[motion.START][0], curves[motion.START_RUN][0]
        )
        np.testing.assert_array_equal(
            curves[motion.FASTER][0], curves[motion.START_RUN][-1]
        )
        np.testing.assert_array_equal(curves[motion.SLOWER][0], curves[motion.RUN][0])
        np.testing.assert_array_equal(curves[motion.SLOWER][-1], walk[0])

    def test_reject_discontinuous_or_overwritten_samples(self):
        data = motion.controls()
        data[motion.TURN].append(motion.controls()[motion.WALK][0])
        with self.assertRaises(ValueError):
            motion.motions(data)
        data = motion.controls()
        data[motion.RUN][-1][4][0] += 1
        with self.assertRaises(ValueError):
            motion.motions(data)
        bad = motion.controls()[motion.STOP_RUN][0]
        with self.assertRaises(ValueError):
            motion.rows([bad, bad])
        bad[1][0] = np.inf
        with self.assertRaises(ValueError):
            motion.rows([bad])

    def test_reject_nested_bow(self):
        with self.assertRaisesRegex(ValueError, "without a bow"):
            motion.fit(None, {("Bow", "rotation"): np.zeros((2, 4))}, 1, None, None)


@unittest.skipUnless(os.getenv("FOREST_PACK"), "Set FOREST_PACK to the upright preview")
class UprightPlayback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        a, doc = subset(Path(os.environ["FOREST_PACK"]), tuple(motion.COUNTS))
        cls.actor = a
        cls.px = prop_scale(a, "RobinHood")
        cls.clips = {c["name"]: c for c in doc["animations"]}
        by_name = {c.name: c for c in a.a.animations}
        cls.poses = {}
        cls.steps = 4
        for name in motion.COUNTS:
            _, tracks, _ = read_tracks(a, cls.clips[name])
            values = sample_tracks(a, by_name[name], tracks, cls.steps)
            cls.poses[name] = world_matrices(a, values)

    def test_clock_and_string(self):
        a = self.actor
        for name, world in self.poses.items():
            clip = self.clips[name]
            t, _, _ = read_tracks(a, clip)
            np.testing.assert_array_equal(
                game_keys(clip["extras"], t), motion.samples(name)
            )
            np.testing.assert_array_equal(winding(a, world, self.px), 0, err_msg=name)
            bow = world[:, a.names["Bow"]]
            scale = np.linalg.norm(bow[:, :3, :3], axis=1)
            np.testing.assert_allclose(
                scale, np.tile([1.0, 0.935, 1.18], (len(bow), 1)), atol=1.0e-6
            )
            midpoint = bow[:, :3, 3] * self.px - DEPTH * bow[:, :3, 2]
            contacts = []
            length = np.zeros(len(bow))
            for sign, node in zip((1, -1), motion.CORDS, strict=True):
                section = world[:, a.names[node]]
                root = section[:, :3, 3] * self.px
                tip = midpoint + sign * HALF * bow[:, :3, 1]
                self.assertLess(
                    np.linalg.norm(root - tip, axis=1).max(), 0.05, (name, node)
                )
                end = root + 63.0 * section[:, :3, 1]
                length += np.linalg.norm(end - root, axis=1)
                contacts.append(end)
            gap = np.linalg.norm(contacts[0] - contacts[1], axis=1)
            self.assertLess(gap.max(), 0.065, name)
            self.assertLess(abs(length - 43.35).max(), 0.85, name)

    def test_matching_upper_body_and_gear(self):
        a = self.actor
        ids = [
            a.names[n] for n in (*motion.JOINTS, *motion.BOW, "Quiver mount", "Staff")
        ]

        def parts(name):
            keys = motion.samples(name) * self.steps
            return self.poses[name][keys][:, ids]

        walk = parts(motion.WALK)
        for name, keys in motion.WALK_POSES.items():
            np.testing.assert_allclose(parts(name)[:-1], walk[list(keys)], atol=2.0e-6)
        np.testing.assert_allclose(
            parts(motion.START)[0], parts(motion.START_RUN)[0], atol=2.0e-6
        )
        np.testing.assert_allclose(
            parts(motion.FASTER)[0], parts(motion.START_RUN)[-1], atol=2.0e-6
        )
        np.testing.assert_allclose(
            parts(motion.SLOWER)[0], parts(motion.RUN)[0], atol=2.0e-6
        )
        np.testing.assert_allclose(parts(motion.SLOWER)[-1], walk[0], atol=2.0e-6)

    @unittest.skipUnless(
        os.getenv("FOREST_PACK_DENSE"), "Set FOREST_PACK_DENSE for subframe contacts"
    )
    def test_sleeves_case_and_staff(self):
        a = self.actor
        arms = [HandClearance(a, side, forearm=True) for side in ("Left", "Right")]
        for name, w in self.poses.items():
            with self.subTest(clip=name):
                for i, (m, v) in enumerate(
                    zip(w, skin_frames(a, w, self.px), strict=True)
                ):
                    for sleeve in arms:
                        self.assertIsNone(sleeve.first(v, m), (name, i))
                    check_equipment(self, a, m, self.px, v, (name, i))


if __name__ == "__main__":
    unittest.main()
