"""Audit all four skinned combat steps, including the two loop seams."""

import os
import unittest
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

import john_footwork as movement
from carryfit import subset
from guard_restore_playback import read_tracks
from halberd import prop_scale
from john_combat import center
from john_combat_checks import check_ankles, check_clearance, check_grip, check_source
from john_gait import SIDES
from skin import skin_batch, skin_rows
from sprite_clock import game_keys
from stock_playback import sample_tracks, world_matrices

NAMES = (movement.WALK, movement.BACK, movement.RIGHT, movement.LEFT)


class Timing(unittest.TestCase):
    def test_six_poses_and_fifteen_units_in_each_direction(self):
        for name in NAMES:
            reverse = name in (movement.BACK, movement.LEFT)
            waits = [2, 1, 1, 2, 1, 1]
            distance = [0, 3, 3, 3, 3, 3]
            frames = [[n, d, 0] for n, d in zip(waits, distance, strict=True)]
            if reverse:
                frames.reverse()
            extra = {"loop": True, "frames": frames}
            movement.check_clock(name, extra)
            _, order, times = movement.clock(reverse)
            self.assertTrue(np.all(np.diff(times) > 0))
            expected = np.r_[0, np.cumsum([f[0] + 1 for f in frames])] / 25
            rows = np.flatnonzero(np.isin(order, movement.KEYS))
            np.testing.assert_array_equal(times[rows], expected)
            self.assertEqual(order[0] % movement.SPAN, order[-1] % movement.SPAN)
            frames[2][1] += 1
            with self.assertRaises(ValueError):
                movement.check_clock(name, extra)


@unittest.skipUnless(
    os.getenv("JOHN_FOOTWORK"), "Set JOHN_FOOTWORK to the fitted LittleJohn.glb"
)
class Playback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        a, doc = subset(Path(os.environ["JOHN_FOOTWORK"]), NAMES)
        cls.actor = a
        cls.clips = {c["name"]: c for c in doc["animations"]}
        cls.px = prop_scale(a, "LittleJohn")
        cls.step = 2
        cls.times = {}
        cls.native = {}
        cls.tracks = {}
        cls.world = {}
        for take in a.a.animations:
            name = take.name
            clip = cls.clips[name]
            t, tr, m = read_tracks(a, clip)
            if set(m.values()) != {"LINEAR"} or not clip["extras"]["loop"]:
                raise ValueError(f"Unexpected playback for {name}")
            cls.times[name] = t.astype(float)
            cls.native[name] = game_keys(clip["extras"], t)
            cls.tracks[name] = tr
            cls.world[name] = world_matrices(a, sample_tracks(a, take, tr, cls.step))

    @unittest.skipUnless(os.getenv("JOHN_DRAW"), "Set JOHN_DRAW for source checks")
    def test_geometry_events_and_other_actions(self):
        check_source(self, Path(os.environ["JOHN_DRAW"]), NAMES)

    def test_shared_guard_seams_and_reversed_sprite_poses(self):
        a = self.actor
        _, guard, _ = read_tracks(a, self.clips[movement.WAIT])
        first = world_matrices(a, guard)[0]

        def registered(name):
            w = self.world[name]
            np.testing.assert_allclose(w[0], w[-1], atol=2e-6)
            keys = self.native[name][:-1] * self.step
            k = keys[-1] if name in movement.PAIRS.values() else keys[0]
            np.testing.assert_allclose(w[k], first, atol=2e-6)
            sample = w[keys]
            q = sample[:, [*a.ids, a.names["Staff"]]].copy()
            q[:, :, :3, 3] -= sample[:, None, a.names[movement.ORIGIN], :3, 3]
            return q

        for forward, reverse in movement.PAIRS.items():
            np.testing.assert_allclose(
                registered(forward), registered(reverse)[::-1], atol=2e-6
            )

    def test_both_grips_and_ankles(self):
        for name, w in self.world.items():
            with self.subTest(clip=name):
                check_ankles(self, w, stationary=False)
                for side, station in (("Left", -10.84), ("Right", 6.24)):
                    np.testing.assert_allclose(
                        check_grip(self, w, side), station, atol=0.005
                    )
                for (joint, kind), row in self.tracks[name].items():
                    if kind != "rotation":
                        continue
                    q = Rotation.from_quat(row)
                    angle = np.rad2deg((q[1:] * q[:-1].inv()).magnitude())
                    self.assertLess(angle.max(), 4, joint)
                    if joint in {"RightHand", "LeftHand"}:
                        rest = Rotation.from_quat(
                            self.actor.nodes[self.actor.names[joint]].rotation
                        )
                        self.assertLess(
                            np.rad2deg((q * rest.inv()).magnitude()).max(), 28, joint
                        )

    def test_mass_acceleration_across_retimed_seams(self):
        for name, w in self.world.items():
            with self.subTest(clip=name):
                dt = np.diff(self.times[name])
                p = center(self.actor, w[:: self.step], self.px) / self.px
                v = np.diff(p, axis=0) / dt[:, None]
                # Include the last-to-first interval on the nonuniform clock.
                acc = (v - np.roll(v, 1, axis=0)) / ((dt + np.roll(dt, 1)) / 2)[:, None]
                self.assertGreater(acc[:, 1].min(), -9.81)
                self.assertLess(acc[:, 1].max(), 15)
                lateral = np.linalg.norm(acc[:, [0, 2]], axis=1)
                self.assertLess(lateral.max(), 14)
                self.assertLess((lateral - 0.98 * (9.81 + acc[:, 1])).max(), 0.05)

    def test_floor_and_triangle_clearance(self):
        def support(k, body):
            self.assertAlmostEqual(body[:, 1].min(), 0, delta=0.01)

        for name, w in self.world.items():
            with self.subTest(clip=name):
                check_clearance(self, w, support)

    def test_lead_foot_and_ground_travel(self):
        a = self.actor
        owner = np.asarray(a.ids)[a.j[np.arange(len(a.j)), a.w.argmax(1)]]
        for name, w in self.world.items():
            forward = name in (movement.WALK, movement.BACK)
            reverse = name in (movement.BACK, movement.LEFT)
            axis = 2 if forward else 0
            t = self.times[name]
            for side in SIDES:
                with self.subTest(clip=name, side=side):
                    ids = [a.names[side + part] for part in ("Foot", "ToeBase")]
                    rows = skin_rows(a, np.flatnonzero(np.isin(owner, ids)))
                    p = skin_batch(rows, w[:: self.step, a.ids] @ a.inv) * self.px
                    # Put the loop into map coordinates and follow the
                    # actual moving contact patch as the heel rolls forward.
                    p[:, :, axis] += (-15 if reverse else 15) * t[:, None] / t[-1]
                    keys = self.native[name]
                    initial = (side == "Left") == forward
                    if reverse:
                        # The opening step continues across the seam.
                        start, end = (2, 5) if initial else (5, 8)
                    else:
                        start, end = (0, 3) if initial else (3, 6)
                    a0 = keys[start]
                    a1 = keys[end] if end <= 6 else keys[end - 6] + len(p) - 1
                    span = np.arange(a0, a1 + 1)
                    if a1 >= len(p):
                        extra = p[1:].copy()
                        extra[:, :, axis] += -15 if reverse else 15
                        p = np.concatenate([p, extra])
                    planted = p[span]
                    low = planted[:, :, 1]
                    self.assertLess(np.abs(low.min(1)).max(), 0.01)
                    indices = (low[:-1] + low[1:]).argmin(1)
                    drift = np.diff(planted, axis=0)[np.arange(len(indices)), indices]
                    self.assertLess(np.abs(drift[:, [0, 2]]).max(), 0.003)
                    airborne = np.setdiff1d(keys[:-1], span % (len(t) - 1))
                    self.assertEqual(len(airborne), 2)
                    self.assertGreater(p[airborne, :, 1].min(), 0.4)


if __name__ == "__main__":
    unittest.main()
