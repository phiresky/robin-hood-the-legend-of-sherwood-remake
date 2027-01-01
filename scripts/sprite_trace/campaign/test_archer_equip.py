"""The Archer can switch grips and reverse each movement on its own clock."""

import os
import unittest
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

import archer_equip as motion
from archer_equip import rise, stance
from carryfit import subset
from greatsword_falls import grip_axis
from guard_restore_playback import read_tracks
from halberd import prop_scale
from leg_posture import orientation
from sprite_clock import game_keys
from test_archer_forward import check_bow, check_mesh
from test_greatsword_falls import check_other_clips, samples


class Controls(unittest.TestCase):
    def test_one_opening_at_the_belt(self):
        records = motion.controls()
        self.assertEqual(set(records), set(motion.ROUTES))
        a, b = [motion.rows(records[name]) for name in motion.ROUTES]
        for x, y in zip(a, b, strict=True):
            np.testing.assert_array_equal(x[0], y[0])
        for record in records.values():
            motion.rows(record)
            for key, values in [
                ("ticks", [0, 0, 2]),
                ("ticks", [0, 1.9]),
                ("fingers", np.zeros_like(record["fingers"])),
            ]:
                with self.assertRaises(ValueError):
                    motion.rows({**record, key: values})

    def test_clock_and_reverse_hold(self):
        for name, (other, _) in motion.ROUTES.items():
            t = motion.clock(name)[:-1]
            for current, reverse in [(name, False), (other, True)]:
                ticks, tracks, copy = motion.timed(current, reverse, t, {"test": t}, 1)
                np.testing.assert_array_equal(ticks, motion.clock(current))
                poses = tracks["test"]
                np.testing.assert_array_equal(poses[:-1], t[::-1] if reverse else t)
                self.assertEqual(poses[-1], poses[-2])
                self.assertEqual(len(copy), len(poses))

    def test_glove_stations(self):
        for name, (_, base) in motion.ROUTES.items():
            loc, hold, take = motion.hands(name, np.array([0.0, 2.0]))
            np.testing.assert_allclose(loc[0, 0], motion.falls.GRIP)
            np.testing.assert_array_equal(hold[0], [1.0, 0.0])
            targets = rise.hands(base, np.array([23.0]))
            np.testing.assert_allclose(loc[1], targets[0][0])
            np.testing.assert_allclose(hold[1], targets[1][0])
            if take is not None:
                np.testing.assert_allclose(
                    [v[1] for v in take], [v[0] for v in targets[2]]
                )


@unittest.skipUnless(os.getenv("ARCHER_EQUIP"), "Set ARCHER_EQUIP to the fitted bank")
class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.actor, cls.doc = subset(
            Path(os.environ["ARCHER_EQUIP"]), tuple(motion.ACTIONS)
        )
        cls.clips = {c["name"]: c for c in cls.doc["animations"]}
        cls.px = prop_scale(cls.actor, "Archer00")
        cls.steps = int(os.getenv("ARCHER_STEPS", "1"))
        cls.frames = {
            name: samples(cls.actor, cls.clips[name], cls.steps)
            for name in motion.ACTIONS
        }

    @unittest.skipUnless(
        os.getenv("ARCHER_PALETTE"), "Set ARCHER_PALETTE for comparison"
    )
    def test_unrelated_clips(self):
        check_other_clips(
            self,
            Path(os.environ["ARCHER_PALETTE"]),
            self.actor,
            self.doc,
            motion.ACTIONS,
        )

    def test_reversed_tracks_and_holds(self):
        for name, (other, _) in motion.ROUTES.items():
            a, b = [self.frames[n][1] for n in (name, other)]
            for w in (a, b):
                np.testing.assert_allclose(
                    w[-1], w[-1 - self.steps], atol=2.0e-6, rtol=0.0
                )
            np.testing.assert_allclose(
                a[: -self.steps], b[: -self.steps][::-1], atol=3.0e-6, rtol=0.0
            )

    def test_exact_native_poses(self):
        def tracks(name):
            clip = self.clips[name]
            times, values, _ = read_tracks(self.actor, clip)
            return game_keys(clip["extras"], times), values

        initial = tracks(motion.GUARD)[1]
        for name, (_, base) in motion.ROUTES.items():
            k, u = tracks(name)
            j, v = tracks(base)
            self.assertEqual(set(initial), set(u))
            self.assertEqual(set(u), set(v))
            for key, t in u.items():
                self.assertTrue(
                    np.array_equal(initial[key][0], t[0])
                    or key[1] == "rotation"
                    and np.array_equal(-initial[key][0], t[0]),
                    key,
                )
                src = v[key][j[7:-1]]
                dst = t[k[1:-1]]
                if key[1] == "rotation":
                    dst = np.where((dst * src).sum(1, keepdims=True) < 0, -dst, dst)
                np.testing.assert_array_equal(dst, src, err_msg=f"{name} {key}")

    def test_grips_and_strings(self):
        for name, (seconds, w) in self.frames.items():
            check_bow(self, self.actor, w, self.px, name, False)
            if name not in motion.ROUTES:
                continue
            early = (25 * seconds) <= 2.0 + 1.0e-6
            tick = np.clip(25 * seconds[early], 0.0, 2.0)
            loc = motion.hands(name, tick)[0]
            arm = w[early]
            b = arm[:, self.actor.names["Bow"]]
            pose = np.c_[
                b[:, :3, 3] * self.px, Rotation.from_matrix(orientation(b)).as_quat()
            ]
            center, axis = stance.contact(
                pose, loc[:, 0], "Left", self.px, sliding=name == motion.GUARD
            )
            h = orientation(arm[:, self.actor.names["LeftHand"]])
            actual = arm[:, self.actor.names["LeftGrasp"], :3, 3] * self.px
            self.assertLess(np.linalg.norm(actual - center, axis=1).max(), 0.014, name)
            self.assertLess(
                np.linalg.norm(h @ grip_axis(self.actor, "Left") - axis, axis=1).max(),
                0.004,
                name,
            )
            pivot = "RightFoot" if name == motion.GUARD else "LeftFoot"
            self.assertLess(
                np.ptp(arm[:, self.actor.names[pivot], :3, 3], axis=0).max() * self.px,
                0.11,
                pivot,
            )

    def test_floor_and_clearance(self):
        for name in motion.ROUTES:
            with self.subTest(name=name):
                check_mesh(self, self.actor, self.frames[name][1], self.px, name)
