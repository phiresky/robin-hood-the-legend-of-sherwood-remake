"""Check the launch, grip, flight, alternating foot contacts and return."""

import os
import unittest
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

import john_guard as guard
import john_low_parry as jump
from carryfit import subset
from guard_restore_playback import read_tracks
from halberd import prop_scale
from john_combat_checks import check_ankles, check_clearance, check_grip, check_source
from john_gait import SIDES
from sprite_clock import game_keys
from sprite_origin import NAME as ORIGIN
from stock_playback import sample_tracks, world_matrices


class Timing(unittest.TestCase):
    def test_native_keys_and_closing_hold(self):
        ticks = [0, 2, 4, 7, 9, 11, 14, 16]
        native = np.array(ticks, dtype="<f4") / 25
        times = jump.clock(native)
        np.testing.assert_array_equal(times[np.r_[jump.KEYS, -1]], native)
        np.testing.assert_allclose(np.diff(times[:-1]), 0.005, atol=1e-8)
        native[4] += 0.04
        with self.assertRaises(ValueError):
            jump.clock(native)

    def test_center_of_mass_and_control_points(self):
        start = np.array([-0.56, 35.70, -0.54])
        end = np.array([1.02, 36.72, 4.73])
        px = 34.6
        path = jump.flight(start, end, px)
        np.testing.assert_allclose(path[[0, -1]], [start, end])
        accel = np.diff(path, n=2, axis=0) / (px * jump.DT**2)
        airborne = accel[jump.OFF : jump.LAND - 1]
        np.testing.assert_allclose(airborne[:, [0, 2]], 0, atol=1e-8)
        np.testing.assert_allclose(airborne[:, 1], -9.81)
        self.assertGreater(accel[:, 1].min(), -9.811)
        self.assertLess(accel[:, 1].max(), 65)
        body, origin, _, grip, _, legs = jump.controls(path)
        np.testing.assert_allclose((body - origin)[3], (body - origin)[4])
        np.testing.assert_allclose(grip[:, 1], 6.24)
        for side in SIDES:
            rows, roll = legs[side]
            out = jump.foot_path(side, rows, roll)
            np.testing.assert_allclose(out[jump.KEYS], rows, atol=0.001)
            np.testing.assert_allclose(
                (rows[:, :3] - origin)[3], (rows[:, :3] - origin)[4]
            )


@unittest.skipUnless(
    os.getenv("JOHN_LOW_PARRY"), "Set JOHN_LOW_PARRY to LittleJohn.glb after the jump"
)
class Playback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        a, doc = subset(Path(os.environ["JOHN_LOW_PARRY"]), (jump.NAME,))
        cls.actor = a
        cls.clips = {c["name"]: c for c in doc["animations"]}
        cls.px = prop_scale(a, "LittleJohn")
        clip = cls.clips[jump.NAME]
        cls.times, cls.tracks, modes = read_tracks(a, clip)
        if set(modes.values()) != {"LINEAR"} or clip["extras"]["loop"]:
            raise ValueError(f"Unexpected playback for {jump.NAME}")
        cls.keys = game_keys(clip["extras"], cls.times)
        cls.step = 3
        tr = sample_tracks(a, a.a.animations[0], cls.tracks, cls.step)
        cls.world = world_matrices(a, tr)
        cls.poses = cls.world[:: cls.step]

    @unittest.skipUnless(
        os.getenv("JOHN_GUARD"), "Set JOHN_GUARD for the input comparison"
    )
    def test_source_geometry_events_and_other_actions(self):
        check_source(self, Path(os.environ["JOHN_GUARD"]), (jump.NAME,))

    def test_shared_poses_and_identical_apex_projections(self):
        np.testing.assert_array_equal(self.keys, np.r_[jump.KEYS, len(jump.SAMPLES)])
        for k, name in [(0, guard.HOLD), (-2, guard.WAIT), (-1, guard.WAIT)]:
            _, tr, _ = read_tracks(self.actor, self.clips[name])
            np.testing.assert_allclose(
                self.poses[k], world_matrices(self.actor, tr)[0], atol=2e-6
            )
        apex = self.poses[self.keys[3:5]].copy()
        origin = apex[:, self.actor.names[ORIGIN], :3, 3].copy()
        self.assertGreater(np.linalg.norm(origin[0] - origin[1]) * self.px, 0.5)
        joints = [*self.actor.ids, self.actor.names["Staff"]]
        apex[:, :, :3, 3] -= origin[:, None]
        np.testing.assert_allclose(apex[0, joints], apex[1, joints], atol=2e-6)

    def test_exported_flight(self):
        c = jump.center(self.actor, self.poses[:-1], self.px)
        np.testing.assert_allclose(c, jump.flight(c[0], c[-1], self.px), atol=0.00006)
        airborne = c[jump.OFF : jump.LAND + 1]
        accel = np.diff(airborne, n=2, axis=0) / (self.px * jump.DT**2)
        np.testing.assert_allclose(accel[:, [0, 2]], 0, atol=0.02)
        np.testing.assert_allclose(accel[:, 1], -9.81, atol=0.02)

    def test_grip_and_angular_limits(self):
        check_ankles(self, self.world, stationary=False)
        right = check_grip(self, self.world, "Right")
        left = check_grip(self, self.world, "Left")
        np.testing.assert_allclose(right, 6.24, atol=0.003)
        self.assertGreater((right - left).min(), 17)
        for (joint, kind), values in self.tracks.items():
            if kind != "rotation":
                continue
            q = Rotation.from_quat(values)
            turn = np.rad2deg((q[1:] * q[:-1].inv()).magnitude())
            self.assertLess(turn.max(), 5, joint)
            if joint in {"RightHand", "LeftHand"}:
                rest = Rotation.from_quat(
                    self.actor.nodes[self.actor.names[joint]].rotation
                )
                self.assertLess(
                    np.rad2deg((q * rest.inv()).magnitude()).max(), 35, joint
                )

    def test_clearance_and_alternating_contacts_between_keys(self):
        a = self.actor
        owner = np.asarray(a.ids)[a.j[np.arange(len(a.j)), a.w.argmax(axis=1)]]
        masks = [
            np.isin(owner, [a.names[s + "Foot"], a.names[s + "ToeBase"]]) for s in SIDES
        ]
        heights = []

        def support(k, body):
            floor = body[:, 1].min()
            if jump.OFF * self.step < k < jump.LAND * self.step:
                self.assertGreater(floor, 0)
            else:
                self.assertAlmostEqual(floor, 0, delta=0.01)
            heights.append([body[mask, 1].min() for mask in masks])

        check_clearance(self, self.world, support)
        h = np.asarray(heights)[:: self.step]
        for j, (up, down) in enumerate(
            [(jump.LIFT, jump.LAND), (jump.OFF, jump.SETTLE)]
        ):
            np.testing.assert_allclose(h[: up + 1, j], 0, atol=0.01)
            np.testing.assert_allclose(h[down:, j], 0, atol=0.01)
            self.assertGreater(h[up + 1 : down, j].min(), 0.01)
        self.assertGreater(h[self.keys[2], 0] - h[self.keys[2], 1], 6)
        self.assertGreater(h[self.keys[5], 1] - h[self.keys[5], 0], 10)
        self.assertGreater(h[self.keys[3:5]].min(), 16)


if __name__ == "__main__":
    unittest.main()
