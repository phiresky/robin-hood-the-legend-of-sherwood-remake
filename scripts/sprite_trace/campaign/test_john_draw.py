"""Audit the shared staff draw and stow in the exported GLB."""

import os
import unittest
from pathlib import Path

import numpy as np
from scipy.spatial import ConvexHull, cKDTree
from scipy.spatial.transform import Rotation

import john_draw as draw
from carryfit import subset
from guard_restore_playback import read_tracks
from halberd import prop_scale
from john_combat_checks import check_ankles, check_clearance, check_grip, check_source
from john_restore_playback import geometry
from leg_posture import orientation
from sprite_clock import game_keys
from stock_playback import sample_tracks, world_matrices


class Timing(unittest.TestCase):
    def test_two_native_clocks_and_holds(self):
        for name, ticks in [
            (draw.UP, [0, 1, 3, 6, 9, 12, 14, 16, 18]),
            (draw.DOWN, [0, 2, 4, 6, 9, 12, 15, 17, 18]),
        ]:
            native = np.array(ticks, dtype="<f4") / 25
            times = draw.clock(name, native)
            rows = np.searchsorted(draw.U, draw.KEYS)
            if name == draw.DOWN:
                rows = len(draw.U) - 1 - rows[::-1]
            np.testing.assert_array_equal(times[np.r_[rows, -1]], native)
            self.assertTrue(np.all(np.diff(times) > 0))
            native[5] += 0.04
            with self.assertRaises(ValueError):
                draw.clock(name, native)


@unittest.skipUnless(
    os.getenv("JOHN_DRAW"), "Set JOHN_DRAW to the fitted LittleJohn.glb"
)
class Playback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        a, doc = subset(Path(os.environ["JOHN_DRAW"]), tuple(draw.TICKS))
        cls.actor = a
        cls.clips = {c["name"]: c for c in doc["animations"]}
        cls.px = prop_scale(a, "LittleJohn")
        cls.step = 2
        cls.poses = {}
        cls.times = {}
        cls.turns = {}
        for take in a.a.animations:
            name = take.name
            clip = cls.clips[name]
            times, tracks, mode = read_tracks(a, clip)
            if set(mode.values()) != {"LINEAR"} or clip["extras"]["loop"]:
                raise ValueError(f"Unexpected playback for {name}")
            if len(times) != len(draw.U) + 1:
                raise ValueError(f"Unexpected number of samples for {name}")
            keys = game_keys(clip["extras"], times)
            np.testing.assert_array_equal(
                times, draw.clock(name, times[keys]).astype("<f4")
            )
            world = world_matrices(a, sample_tracks(a, take, tracks, cls.step))
            np.testing.assert_allclose(world[-1], world[-1 - cls.step], atol=2e-6)
            cls.poses[name] = world[: -cls.step]
            cls.times[name] = times[:-1].astype(float)
            cls.turns[name] = tracks
        # Compare the same physical phase in both directions.
        cls.poses[draw.DOWN] = cls.poses[draw.DOWN][::-1]
        cls.times[draw.DOWN] = cls.times[draw.DOWN][-1] - cls.times[draw.DOWN][::-1]

    @unittest.skipUnless(
        os.getenv("JOHN_LOW_PARRY"), "Set JOHN_LOW_PARRY for source checks"
    )
    def test_source_geometry_events_and_unrelated_animations(self):
        check_source(self, Path(os.environ["JOHN_LOW_PARRY"]), draw.TICKS)

    def test_symmetric_staff_in_upright_pose(self):
        a = self.actor
        i = a.names["Staff"]
        prim = a.a.meshes[a.nodes[i].mesh].primitives[0]
        attrs = prim.attributes
        features = np.column_stack(
            [
                a.get(attrs.POSITION) * self.px,
                a.get(attrs.NORMAL),
                a.get(attrs.COLOR_0),
                a.get(attrs._SPRITE_TINT),
            ]
        )
        mirror = features.copy()
        mirror[:, [1, 2, 4, 5]] *= -1
        distance, mapping = cKDTree(features).query(mirror)
        self.assertLess(distance.max(), 1e-4)
        self.assertEqual(len(np.unique(mapping)), len(features))
        faces = a.get(prim.indices).reshape(-1, 3)

        def ordered(triangles):
            rows = np.arange(len(triangles))[:, None]
            cols = (triangles.argmin(1)[:, None] + np.arange(3)) % 3
            return {tuple(f) for f in triangles[rows, cols]}

        self.assertEqual(ordered(faces), ordered(mapping[faces]))
        for source, k in [(draw.STAND, 0), (draw.WAIT, -1)]:
            _, tracks, _ = read_tracks(a, self.clips[source])
            ref = world_matrices(a, tracks)[0]
            if k == 0:
                ref[i, :3, 1:3] *= -1
            for poses in self.poses.values():
                np.testing.assert_allclose(poses[k], ref, atol=2e-6)

    def test_registered_motion_is_reversible(self):
        a = self.actor

        def registered(w):
            q = w[:, [*a.ids, a.names["Staff"]]].copy()
            q[:, :, :3, 3] -= w[:, None, a.names[draw.ORIGIN], :3, 3]
            return q

        np.testing.assert_allclose(
            registered(self.poses[draw.UP]),
            registered(self.poses[draw.DOWN]),
            atol=2e-6,
        )

    def test_open_hands_then_fixed_grip(self):
        a = self.actor
        take = np.searchsorted(draw.U, draw.TAKE) * self.step
        reach = np.searchsorted(draw.U, draw.KEYS[1]) * self.step
        for w in self.poses.values():
            check_ankles(self, w, stationary=False)
            shaft = w[:, a.names["Staff"]]
            self.assertGreater(np.linalg.norm(shaft[:, :3, 1], axis=1).min(), 0)
            for side, k in [
                ("Right", reach),
                ("Left", np.searchsorted(draw.U, draw.KEYS[-2]) * self.step),
            ]:
                hand = w[k, a.names[side + "Hand"]]
                center, _ = geometry(a, side)
                d = (hand[:3, 3] - shaft[k, :3, 3]) * self.px + orientation(
                    hand
                ) @ center
                axis = orientation(shaft[k])[:, 1]
                self.assertGreater(np.linalg.norm(np.cross(d, axis)), 6.0)
            right = check_grip(self, w[take:], "Right")
            left = check_grip(self, w[-1:], "Left")
            np.testing.assert_allclose(right, 6.24, atol=0.01)
            self.assertGreater(right[-1] - left[0], 17.0)

    def test_no_large_turns_or_wrist_collapse(self):
        for values in self.turns.values():
            for (name, kind), row in values.items():
                if kind != "rotation":
                    continue
                q = Rotation.from_quat(row)
                self.assertLess(
                    np.rad2deg((q[1:] * q[:-1].inv()).magnitude()).max(), 5, name
                )
                for joint, bound in (
                    ("Hand", 39),
                    ("Shoulder", 23),
                    ("ForeArm", 110),
                    ("Arm", 90),
                ):
                    if name in ("Right" + joint, "Left" + joint):
                        node = self.actor.nodes[self.actor.names[name]]
                        base = Rotation.from_quat(node.rotation or [0, 0, 0, 1])
                        self.assertLess(
                            np.rad2deg((q * base.inv()).magnitude()).max(), bound, name
                        )

    def test_ballistic_step(self):
        landing = np.searchsorted(draw.U, draw.LAND)
        for name, poses in self.poses.items():
            w = poses[:: self.step][: landing + 1]
            p = draw.center(self.actor, w, self.px) / self.px
            t = self.times[name][: landing + 1, None]
            # Test the complete arc even on each nonuniform native clock.
            line = p[0] + (p[-1] - p[0]) * (t / t[-1])
            line[:, 1:2] += 4.905 * t * (t[-1] - t)
            np.testing.assert_allclose(p, line, atol=1e-6)

    def test_clearance_and_support_between_keys(self):
        # The two actions differ by a translation until ground contact.
        # Test all triangles on the draw and apply the measured difference
        # to both soles and the staff to check the second flight.
        a = self.actor
        w = self.poses[draw.UP]
        origin = a.names[draw.ORIGIN]
        dy = (self.poses[draw.DOWN][:, origin, 1, 3] - w[:, origin, 1, 3]) * self.px
        c = draw.center(a, w, self.px)
        landing = np.searchsorted(draw.U, draw.LAND) * self.step

        def support(k, body):
            low = body[:, 1].min()
            if 0 < k < landing:
                self.assertGreater(low, 0)
                self.assertGreater(low + dy[k], 0)
                self.assertGreaterEqual(dy[k], -1e-4)
                return
            self.assertAlmostEqual(low, 0, delta=0.01)
            self.assertAlmostEqual(low + dy[k], 0, delta=0.01)
            ground = body[body[:, 1] < 0.35][:, [0, 2]]
            edges = ConvexHull(ground).equations
            self.assertLess((edges[:, :2] @ c[k, [0, 2]] + edges[:, 2]).max(), 0)

        check_clearance(self, w, support)


if __name__ == "__main__":
    unittest.main()
