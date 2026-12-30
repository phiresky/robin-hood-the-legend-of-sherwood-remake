"""Motion, frame timing, rigid armature and equipment checks for the arrow pull."""

import os
import unittest
from pathlib import Path

import numpy as np
from carryfit import subset
from cast_export import game_keys
from forest_recoil import (
    ACTIONS,
    ARMED,
    CROUCHED,
    STANDING,
    STEPS,
    VISIBILITY,
    fits,
    solve,
)
from halberd import prop_scale
from repair_cast import tracks_for
from scipy.spatial.transform import Rotation
from sling_clearance import prop
from stock_playback import sample_tracks, world_matrices


class ArrowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fitted = fits()

    def solve_clip(self, name):
        frames = [[n, 0, 0] for n in self.fitted[name]["wait"]]
        extras = {"frames": frames, "loop": False}
        native = np.r_[0, np.cumsum([r[0] + 1 for r in frames])] / 25
        times = native
        if name == STANDING:
            times = np.r_[
                native[0],
                np.linspace(native[1], native[2], 17)[:-1],
                np.linspace(native[2], native[3], 17)[:-1],
                native[3:],
            ]
        times = times.astype("<f4")
        refined, tr = solve(name, extras, times, self.fitted)
        return times, refined, game_keys(extras, refined), tr

    def test_existing_timestamps_and_settled_final_pose(self):
        for name in ACTIONS:
            times, refined, indices, tr = self.solve_clip(name)
            with self.subTest(name=name):
                self.assertTrue(np.all(np.isin(times, refined)))
                self.assertTrue(np.all(np.diff(indices[:-1]) >= STEPS))
                self.assertIn(("Quiver mount", "translation"), tr)
                self.assertIn(("RightHand", "rotation"), tr)
                for (_, kind), v in tr.items():
                    self.assertEqual(len(v), len(refined))
                    self.assertEqual(v.dtype, np.dtype("<f4"))
                    np.testing.assert_array_equal(v[-1], v[-2])
                    if kind == "rotation":
                        np.testing.assert_allclose(
                            np.linalg.norm(v, axis=1), 1, atol=2e-7
                        )
                        self.assertTrue(np.all((v[1:] * v[:-1]).sum(1) > 0))

    def test_release_and_flight(self):
        for name in ACTIONS:
            _, _, indices, tr = self.solve_clip(name)
            scale = tr[VISIBILITY]
            stop = indices[-2] if name != ARMED else len(scale)
            self.assertTrue((scale[:stop] == scale[0]).all())
            self.assertTrue((scale[stop:] == 0).all())
            direction = Rotation.from_quat(
                tr["ExtractionArrow", "rotation"]
            ).as_matrix()[:, :, 1]
            tip = tr["ExtractionArrow", "translation"] * 34.453
            center = tip - 8.75 * direction
            release = indices[7 + int(name == CROUCHED)]
            self.assertGreater(
                center[release, 1] - center[indices[-2 - int(name != ARMED)], 1], 19
            )
            self.assertGreater(direction[release, 0], 0.9)
            rear = tip - 17.5 * direction
            self.assertGreater(min(tip[:stop, 1].min(), rear[:stop, 1].min()), 0)

    def test_reject_retimed_source(self):
        frames = [[n] for n in self.fitted[STANDING]["wait"]]
        frames[1][0] += 1
        with self.assertRaises(ValueError):
            solve(
                STANDING, {"frames": frames, "loop": False}, np.arange(44), self.fitted
            )

    @unittest.skipUnless(
        os.getenv("FOREST_REVIEW"), "Set FOREST_REVIEW to the review bank"
    )
    def test_reload_grips_and_floor(self):
        a, _ = subset(Path(os.environ["FOREST_REVIEW"]), ACTIONS)
        px = prop_scale(a, "RobinHood")
        self.assertEqual({c.name for c in a.a.animations}, set(ACTIONS))
        for c in a.a.animations:
            tracks = tracks_for(a, c)
            samples = sample_tracks(a, c, tracks, 4)
            t = a.get(c.samplers[0].input).ravel()
            ids = game_keys(c.extras, t)
            w = world_matrices(a, samples)
            j = np.interp(np.arange(len(w)) / 4, ids, np.arange(len(ids))) - int(
                c.name == CROUCHED
            )
            for label, side, held in [
                ("ExtractionArrow", "Right", (j >= 5) & (j <= 7)),
                ("Staff", "Left", np.full(len(w), c.name == ARMED)),
            ]:
                if not held.any():
                    continue
                hand = w[held, a.names[side + "Grasp"], :3, 3]
                shaft = w[held, a.names[label]]
                axis = shaft[:, :3, 1]
                axis = axis / np.linalg.norm(axis, axis=1, keepdims=True)
                gap = (
                    np.linalg.norm(np.cross(shaft[:, :3, 3] - hand, axis), axis=1) * px
                )
                self.assertLess(float(gap.max()), 0.04, (label, c.name))
            visible = (
                np.linalg.norm(w[:, a.names["ExtractionArrow"], :3, 1], axis=1) > 0.0001
            )
            floor = min(
                prop(a, m, "ExtractionArrow", px)[0][:, 1].min() for m in w[visible]
            )
            self.assertGreater(floor, 0)
