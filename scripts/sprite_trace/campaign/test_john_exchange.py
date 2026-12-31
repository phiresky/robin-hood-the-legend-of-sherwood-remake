"""Audit the short staff exchanges on exported keys and halfway between them."""

import os
import unittest
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

import john_exchange as exchange
from carryfit import subset
from guard_restore_playback import read_tracks
from halberd import prop_scale
from john_combat import center
from john_combat_checks import check_grip, check_source, check_stance
from john_restore_playback import geometry
from leg_posture import orientation
from sprite_clock import game_keys
from stock_playback import sample_tracks, world_matrices


class Timing(unittest.TestCase):
    def test_require_the_six_native_poses(self):
        for name in exchange.ACTIONS:
            frames = [[n, 0, 0] for n in (1, 2, 1, 2, 1, 1)]
            extra = {"frames": frames, "loop": False}
            exchange.check_clock(name, extra)
            frames[4][1] = 1
            with self.assertRaises(ValueError):
                exchange.check_clock(name, extra)
            frames[4][1] = 0
            frames[2][0], frames[3][0] = 2, 1
            with self.assertRaises(ValueError):
                exchange.check_clock(name, extra)

    def test_fingers_open_only_on_the_windup_and_recovery(self):
        offset, fingers, thumb = exchange.release(exchange.TICKS)
        np.testing.assert_array_equal(offset[[0, 2, 3, 4, 6]], 0)
        np.testing.assert_allclose(offset[1], offset[5])
        self.assertGreater(np.linalg.norm(offset[1, :2]), 7)
        np.testing.assert_allclose(fingers[[1, 5]], 0.21)
        np.testing.assert_allclose(thumb[[1, 5]], 1.17)

    def test_staff_arcs_do_not_move_any_sprite_key(self):
        for name in exchange.ACTIONS:
            center = np.zeros((len(exchange.TICKS), 3))
            exchange.clear_body(name, exchange.TICKS, center)
            np.testing.assert_array_equal(center, 0)


@unittest.skipUnless(
    os.getenv("JOHN_EXCHANGE"), "Set JOHN_EXCHANGE to the fitted LittleJohn.glb"
)
class Playback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        a, doc = subset(Path(os.environ["JOHN_EXCHANGE"]), exchange.ACTIONS)
        cls.actor = a
        cls.clips = {c["name"]: c for c in doc["animations"]}
        cls.px = prop_scale(a, "LittleJohn")
        cls.times = {}
        cls.native = {}
        cls.tracks = {}
        cls.world = {}
        for take in a.a.animations:
            name = take.name
            clip = cls.clips[name]
            exchange.check_clock(name, clip["extras"])
            t, tr, m = read_tracks(a, clip)
            if set(m.values()) != {"LINEAR"}:
                raise ValueError(f"Unexpected interpolation for {name}")
            cls.times[name] = t.astype(float)
            cls.native[name] = game_keys(clip["extras"], t)
            cls.tracks[name] = tr
            cls.world[name] = world_matrices(a, sample_tracks(a, take, tr, 2))
        if cls.world.keys() != set(exchange.ACTIONS):
            raise ValueError("Missing staff exchanges")

    @unittest.skipUnless(
        os.getenv("JOHN_FOOTWORK"), "Set JOHN_FOOTWORK for source checks"
    )
    def test_mesh_events_and_unchanged_actions(self):
        check_source(self, Path(os.environ["JOHN_FOOTWORK"]), exchange.ACTIONS)

    def test_guard_closing_key_and_repeated_frames(self):
        _, guard, _ = read_tracks(self.actor, self.clips[exchange.WAIT])
        first = world_matrices(self.actor, guard)[0]
        for name, w in self.world.items():
            keys = self.native[name]
            with self.subTest(clip=name):
                np.testing.assert_array_equal(
                    self.times[name][keys], (exchange.TICKS / 25).astype("<f4")
                )
                poses = w[keys * 2]
                for k in (0, -1):
                    np.testing.assert_allclose(poses[k], first, atol=2e-6)
                np.testing.assert_allclose(poses[3], poses[4], atol=2e-6)
                if name in exchange.LOW:
                    np.testing.assert_allclose(poses[1], poses[5], atol=2e-6)

    def test_contacts_and_release(self):
        a = self.actor
        for name, w in self.world.items():
            with self.subTest(clip=name):
                right = check_grip(self, w, "Right")
                strike = name in exchange.STRIKES
                self.assertLess(np.abs(right).max(), 23 if strike else 13)
                if name != exchange.LOW_LEFT:
                    left = check_grip(self, w, "Left")
                    self.assertGreater((right - left).min(), 11)
                    self.assertLess(np.abs(left).max(), 30 if strike else 19)
                    continue
                keys = self.native[name] * 2
                held = np.r_[0, keys[2] : keys[4] + 1, keys[6]]
                check_grip(self, w[held], "Left")
                # Follow the thumb-side opening through the release. A pole
                # sliding through the palm can pass a wrist-distance check.
                u = np.linspace(0, 14, len(w))
                delta, _, _ = exchange.release(u)
                hand = w[:, a.names["LeftHand"]]
                tip, axis = geometry(a, "Left", palm_offset=delta)
                pole = w[:, a.names["Staff"]]
                rel = (hand[:, :3, 3] - pole[:, :3, 3]) * self.px
                p = rel + np.einsum("nij,nj->ni", orientation(hand), tip)
                direction = orientation(pole)[:, :, 1]
                err = np.linalg.norm(np.cross(p, direction), axis=1)
                self.assertLess(err[::2].max(), 0.005)
                self.assertLess(err.max(), 0.12)
                self.assertLess(
                    np.linalg.norm(orientation(hand) @ axis - direction, axis=1).max(),
                    0.003,
                )

    def test_striking_end_and_sliding_grip(self):
        for name in exchange.STRIKES:
            with self.subTest(clip=name):
                w = self.world[name]
                contact = self.native[name][3] * 2
                forward = (
                    1
                    if name in (exchange.SWING_RIGHT, exchange.LOW_SWING_RIGHT)
                    else -1
                )
                pole = w[:, self.actor.names["Staff"]]
                axis = orientation(pole)[contact, :, 1]
                self.assertGreater(forward * axis[2], 0.7)
                tip = pole[contact, :3, 3] * self.px + forward * 39.5 * axis
                self.assertGreater(tip[2], 51)
                self.assertGreater(tip[1], 0)
                if name in (exchange.LOW_SWING_RIGHT, exchange.LOW_SWING_LEFT):
                    self.assertLess(tip[1], 17)
                else:
                    self.assertGreater(tip[1], 22)
                for side in ("Left", "Right"):
                    station = check_grip(self, w, side)
                    self.assertLess(station[contact] * forward, -1.5)
                    self.assertGreater((station[0] - station[contact]) * forward, 11)
                    elapsed = np.diff(self.times[name])
                    rate = np.abs(np.diff(station[::2])) / elapsed / self.px
                    self.assertLess(rate.max(), 6.1)

    def test_pole_and_joint_turns(self):
        limits = {"Shoulder": 25, "Arm": 105, "ForeArm": 125, "Hand": 40}
        for name, tr in self.tracks.items():
            for (joint, kind), v in tr.items():
                if kind != "rotation":
                    continue
                with self.subTest(clip=name, joint=joint):
                    r = Rotation.from_quat(v)
                    self.assertLess(
                        np.rad2deg((r[1:] * r[:-1].inv()).magnitude()).max(), 9
                    )
                    label = joint.removeprefix("Left").removeprefix("Right")
                    if label in limits:
                        base = self.actor.nodes[self.actor.names[joint]].rotation
                        turn = r * Rotation.from_quat(base).inv()
                        self.assertLess(
                            np.rad2deg(turn.magnitude()).max(), limits[label]
                        )

    def test_ground_reaction_and_planted_boot(self):
        for name, w in self.world.items():
            with self.subTest(clip=name):
                boot = w[:, self.actor.names["RightFoot"], :3, 3]
                self.assertLess(np.ptp(boot, axis=0).max() * self.px, 0.01)
                p = center(self.actor, w[::2], self.px) / self.px
                dt = np.diff(self.times[name])
                v = np.diff(p, axis=0) / dt[:, None]
                if name in exchange.STRIKES:
                    # Check the join as well as the frame before guard.
                    v = np.vstack([v[-1], v])
                    dt = np.r_[dt[-1], dt]
                acc = 2 * np.diff(v, axis=0) / (dt[1:] + dt[:-1])[:, None]
                vertical = 9.81 + acc[:, 1]
                self.assertGreater(vertical.min(), 0)
                self.assertLess(vertical.max(), 28)
                self.assertLess(
                    (np.linalg.norm(acc[:, [0, 2]], axis=1) - vertical).max(), 0
                )

    def test_balance_and_triangle_clearance(self):
        for name, w in self.world.items():
            with self.subTest(clip=name):
                check_stance(self, w, stationary=False)


if __name__ == "__main__":
    unittest.main()
