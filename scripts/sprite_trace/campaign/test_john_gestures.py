"""Exercise Little John's idle, folded hands and whistle at the exported keys."""

import os
import unittest
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

import john_gestures as gestures
from carryfit import subset
from guard_restore_playback import read_tracks
from halberd import prop_scale
from hand_intersections import hand_mask
from shoulder_ready import STAND, controls, traverse
from sprite_clock import game_keys
from stock_playback import world_matrices
from test_shoulder_ready import check_stance

TICKS = {
    gestures.FOLD: [0, 2, 6, 8],
    gestures.OPEN: [0, 2, 5, 7],
    gestures.REST: [0, 7, 10, 13, 29, 34, 39],
    gestures.RANDOM: [0, 2, 5, 10, 14, 17],
    gestures.WHISTLE: [0, 2, 4, 9, 12, 15, 31, 34, 38, 40, 41],
}


class Timing(unittest.TestCase):
    def test_controls(self):
        for (node, kind), values in controls(gestures.__file__).items():
            self.assertEqual(values.shape, (10, 4 if kind == "rotation" else 3), node)
            if kind == "rotation":
                np.testing.assert_allclose(np.linalg.norm(values, axis=1), 1, atol=1e-6)

    def test_whistle_hold(self):
        native = np.array(TICKS[gestures.WHISTLE], dtype="<f4") / 25
        times, route = gestures.whistle_timing(native)
        track = {("Hips", "translation"): np.arange(4 * gestures.SIGNAL_STEPS + 1)}
        t, tracks = traverse(track, times, route, gestures.SIGNAL_STEPS)
        self.assertTrue(np.all(np.diff(t) > 0))
        values = next(iter(tracks.values()))
        np.testing.assert_allclose(t[values == values.max()] * 25, [12, 15, 28])
        np.testing.assert_array_equal(values[:65], values[-2:-67:-1])
        with self.assertRaises(ValueError):
            gestures.whistle_timing(native[:-1])
        with self.assertRaises(ValueError):
            traverse(track, native, [0, 2], 4)


@unittest.skipUnless(
    os.getenv("JOHN_GESTURES"), "set JOHN_GESTURES to the fitted LittleJohn.glb"
)
class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        actor, doc = subset(Path(os.environ["JOHN_GESTURES"]), ())
        cls.actor = actor
        cls.px = prop_scale(actor, "LittleJohn")
        clips = {c["name"]: c for c in doc["animations"]}
        cls.source = {}
        cls.world = {}
        for name in (*gestures.ACTIONS, STAND):
            clock, tracks, modes = read_tracks(actor, clips[name])
            keys = game_keys(clips[name]["extras"], clock)
            if name in TICKS:
                np.testing.assert_array_equal(
                    clock[keys], np.array(TICKS[name], dtype="<f4") / 25
                )
            cls.source[name] = clock, tracks, modes
            cls.world[name] = world_matrices(
                actor, {key: v[keys] for key, v in tracks.items()}
            )

    def test_idle_joins_and_repeated_frames(self):
        w = self.world
        rest = w[gestures.REST]
        call = w[gestures.WHISTLE]
        np.testing.assert_array_equal(rest[:4], rest[-1:2:-1])
        np.testing.assert_array_equal(call[:5], call[-2:4:-1])
        np.testing.assert_array_equal(w[gestures.FOLD][:-1], w[gestures.OPEN][-2::-1])
        for pose in (w[gestures.OPEN][-1], w[gestures.FOLD][0], call[0], call[-1]):
            np.testing.assert_array_equal(pose, w[STAND][0])
        for pose in (
            w[gestures.OPEN][0],
            w[gestures.FOLD][-1],
            w[gestures.RANDOM][0],
            w[gestures.RANDOM][-1],
        ):
            np.testing.assert_array_equal(pose, rest[0])

    def test_fingers_reach_mouth(self):
        actor = self.actor
        head = [
            i
            for i, n in enumerate(actor.ids)
            if actor.nodes[n].name in ("Head", "headfront")
        ]
        face = np.where(np.isin(actor.j, head), actor.w, 0).sum(1) > 0.55
        body = actor.skin(self.world[gestures.WHISTLE][5]) * self.px
        for side in ("Left", "Right"):
            palm = body[hand_mask(actor, side)]
            dist, _ = cKDTree(body[face]).query(palm)
            self.assertLess(dist.min(), 0.3)
            self.assertLess(abs(palm[dist.argmin(), 1] - 61), 1.15)
            self.assertLess(palm[:, 1].max(), 64)

    def test_clearance(self):
        check_stance(
            self,
            self.actor,
            self.px,
            self.world[STAND][0],
            self.source,
            gestures.ACTIONS,
        )


if __name__ == "__main__":
    unittest.main()
