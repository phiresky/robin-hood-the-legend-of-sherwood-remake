"""Check the transfer of weight and the seam into BeingDeadBow."""

import os
import unittest
from pathlib import Path

import numpy as np

import forest_collapse as collapse
import forest_contacts
import forest_stance as stance
from carryfit import subset
from forest_bow_reaction import DEAD, DIE, STEPS
from guard_restore_playback import read_tracks
from halberd import prop_scale
from hand_intersections import HandClearance
from skin import skin_frames
from sprite_clock import game_keys
from stock_playback import sample_tracks, world_matrices


class CollapsePath(unittest.TestCase):
    def test_registration_follows_all_loose_props(self):
        base = np.array([-1.0, -2.0])
        path = np.array([[0.5, 1.0], [-1.0, 3.0]])
        raw = {
            (name, "translation"): np.full((2, 3), k / 10.0)
            for k, name in enumerate(
                ("Hips", "Bow", "Staff", "Top string", "Bottom string", "Quiver mount")
            )
        }
        tr = raw.copy()
        stance.register(tr, base, 35.0, travel=path)
        shift = tr[stance.ORIGIN, "translation"]
        np.testing.assert_allclose(shift * 35.0, np.c_[path[:, 0], -base, path[:, 1]])
        for key, original in raw.items():
            scale = {"Hips": 100.0, "Quiver mount": 0.0}.get(key[0], 1.0)
            np.testing.assert_allclose(tr[key] - shift * scale, original, atol=1e-10)
        with self.assertRaises(ValueError):
            stance.register(raw.copy(), base, 35.0, travel=path[:1])
        with self.assertRaises(ValueError):
            stance.register(raw.copy(), base, 35.0, travel=path * np.nan)

    def test_curves_cover_whole_fall(self):
        data = collapse.controls()
        for name, width in (
            ("legs", 25),
            ("left", 17),
            ("right", 17),
            ("bow", 11),
            ("staff", 8),
            ("travel", 3),
        ):
            rows = np.asarray(data[name])
            self.assertEqual(rows.shape[1], width, name)
            self.assertTrue(np.all(np.diff(rows[:, 0]) > 0), name)
            self.assertTrue(np.isfinite(rows).all(), name)
            self.assertEqual(rows[0, 0], 0, name)
            self.assertEqual(rows[-1, 0], 7 if name == "travel" else 7 * STEPS, name)
        tr = {}
        collapse.body(tr, data, np.arange(7 * STEPS + 1) / STEPS)
        for k in (*collapse.LEGS, "Hips", "Spine", "Head", "Quiver mount"):
            r = tr[k, "rotation"]
            np.testing.assert_allclose(np.linalg.norm(r, axis=1), 1.0, atol=1e-6)
            # Successive local rotations stay within five degrees.
            self.assertGreater(
                np.min(abs((r[1:] * r[:-1]).sum(1))), np.cos(np.deg2rad(2.5)), k
            )


@unittest.skipUnless(
    os.getenv("FOREST_COLLAPSE"), "Set FOREST_COLLAPSE to the exported GLB"
)
class CollapseExport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = Path(os.environ["FOREST_COLLAPSE"])
        a, doc = subset(cls.src, (DIE, DEAD))
        cls.actor = a
        cls.px = prop_scale(a, "RobinHood")
        cls.clips = {c["name"]: c for c in doc["animations"]}
        cls.times, tr, _ = read_tracks(a, cls.clips[DIE])
        c = next(c for c in a.a.animations if c.name == DIE)
        cls.world = world_matrices(a, sample_tracks(a, c, tr, 2))

    def test_end_pose_and_events(self):
        e = self.clips[DIE]["extras"]
        self.assertEqual(e["actionDone"], 7)
        self.assertFalse(e["loop"])
        np.testing.assert_array_equal(
            game_keys(e, self.times), np.r_[np.arange(8) * STEPS, 7 * STEPS + 1]
        )
        dead = self.clips[DEAD]
        self.assertEqual(dead["extras"]["actionDone"], 0)
        times, tr, _ = read_tracks(self.actor, dead)
        self.assertEqual(len(times), 2)
        for m in world_matrices(self.actor, tr):
            for last in self.world[-3:]:
                np.testing.assert_allclose(m, last, atol=2e-6)

    def test_support(self):
        a, w, px = self.actor, self.world, self.px
        knee = w[:, a.names["RightLeg"], :3, 3] * px
        # The knee is the pivot during the pause before the body rolls forward.
        self.assertLess(
            np.ptp(knee[9 * STEPS // 2 : 8 * STEPS + 1], axis=0).max(), 0.65
        )
        base = np.array([points[:, 1].min() for points in skin_frames(a, w, px)])
        self.assertLess(abs(base[::2]).max(), 0.0001)
        self.assertLess(abs(base).max(), 0.03)
        boots = [a.names[s + "Foot"] for s in ("Right", "Left")]
        self.assertTrue((w[12 * STEPS, boots, 1, 3] > w[-1, boots, 1, 3]).all())

    @unittest.skipUnless(
        os.getenv("FOREST_COLLAPSE_DENSE"), "Enable full triangle audit"
    )
    def test_contacts(self):
        for side in stance.SOLES:
            hand = HandClearance(self.actor, side)
            self.assertIsNone(hand.first_self_crossing(self.actor, self.world), side)
        count, _ = forest_contacts.check(self.src, samples=2, collapse_only=True)
        self.assertEqual(count, 2 * (7 * STEPS + 2))
