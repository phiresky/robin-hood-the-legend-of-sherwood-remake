"""Exercise Robin's combat footwork on both playback clocks and the skinned mesh."""

import os
import unittest

import numpy as np
from scipy.spatial.transform import Rotation

import forest_guard as guard
import forest_stride as step
from guard_restore_playback import read_tracks
from skin import skin_batch, skin_rows
from sprite_clock import game_keys
from stock_playback import world_matrices
from test_forest_relax import CombatMotion, check_clearance, winding


class StepClock(unittest.TestCase):
    def test_loops(self):
        for back, forward in step.REVERSE.items():
            seq = step.sequence(forward)
            reverse = step.sequence(back)
            native = seq[: -1 : step.STEPS]
            np.testing.assert_array_equal(
                reverse[:: step.STEPS], np.r_[native[::-1], native[-1]]
            )
            self.assertEqual(len(set(seq[:-1])), step.PERIOD)
            self.assertEqual(set(seq), set(reverse))
            self.assertEqual(seq[0], 0)
            self.assertEqual(seq[-1], 0)
        self.assertEqual(
            set(step.sequence(step.FORWARD)) & set(step.sequence(step.RIGHT)), {0}
        )
        with self.assertRaises(ValueError):
            step.sequence("Unknown")

    def test_reverse_timing(self):
        source = np.array([0, 3, 5, 7, 10, 12, 14]) / 25
        native = np.array([0, 2, 4, 7, 9, 11, 14]) / 25
        times, travel = step.reverse_clock(source, native)
        np.testing.assert_array_equal(times[::16], native)
        np.testing.assert_allclose(travel[::16] * 14, [1, 1, 0, 1, 1, 0, 1], atol=1e-10)
        self.assertTrue(np.all(np.diff(times) > 0))
        self.assertAlmostEqual(travel[-1], travel[0])
        for bad in (native[:-1], native + 1, native * 0):
            with self.assertRaises(ValueError):
                step.reverse_clock(source, bad)


@unittest.skipUnless(
    os.getenv("FOREST_STRIDE"), "Set FOREST_STRIDE to the combat step GLB"
)
class StepPlayback(CombatMotion, unittest.TestCase):
    variable = "FOREST_STRIDE"
    actions = step.ORDER

    def test_registered_poses(self):
        a = self.actor
        _, base, _ = read_tracks(a, self.clips[guard.GUARD])
        guard_pose = world_matrices(a, base)[0]
        shared = {}
        for name, order in self.actions.items():
            clip = self.clips[name]
            extras = clip["extras"]
            self.assertTrue(extras["loop"])
            self.assertEqual(extras["actionDone"], 5)
            self.assertEqual(sum(f[1] for f in extras["frames"]), 15)
            # Compare stored poses before a quaternion interpolation round trip.
            times, tracks, _ = read_tracks(a, clip)
            w = world_matrices(a, tracks)
            np.testing.assert_array_equal(w[0], w[-1])
            native = game_keys(extras, times)
            np.testing.assert_array_equal(step.sequence(name)[native], order)
            np.testing.assert_array_equal(w[native[order.index(0)]], guard_pose)
            # Reverse clocks can move the whole pose by one tick of travel.
            # The original sprite registration must cancel all that motion.
            indices = list(a.ids) + [
                a.names[n] for n in ("Bow", "Staff", "Top string", "Bottom string")
            ]
            registered = w[:, indices].copy()
            registered[:, :, :3, 3] -= w[:, a.names["SpriteOrigin"], None, :3, 3]
            for k, pose in zip(step.sequence(name), registered, strict=True):
                np.testing.assert_allclose(
                    pose, shared.setdefault(k, pose), rtol=0, atol=2e-7
                )

    def test_contact_and_speed(self):
        a = self.actor
        for name, w in self.poses.items():
            shaft = w[:, a.names["Staff"]]
            axis = shaft[:, :3, 1]
            times, tracks, _ = read_tracks(a, self.clips[name])
            for side in ("Right", "Left"):
                h = w[:, a.names[side + "Grasp"], :3, 3]
                delta = (h - shaft[:, :3, 3]) * self.px
                gap = np.linalg.norm(np.cross(delta, axis), axis=1)
                self.assertLess(gap.max(), 0.01, (name, side))
                self.assertLess(np.ptp((delta * axis).sum(1)), 0.01, (name, side))
                for joint in ("Arm", "ForeArm", "Hand"):
                    r = Rotation.from_quat(tracks[side + joint, "rotation"])
                    speed = np.degrees((r[1:] * r[:-1].inv()).magnitude()) / np.diff(
                        times
                    )
                    self.assertLess(speed.max(), 175, (name, side, joint))
            np.testing.assert_array_equal(winding(a, w, self.px), 0)

    def test_toe_plants(self):
        a = self.actor
        owner = np.asarray(a.ids)[a.j[np.arange(len(a.j)), np.argmax(a.w, axis=1)]]
        home = self.poses[step.FORWARD][0]
        for side in ("Right", "Left"):
            joints = [a.names[side + n] for n in ("Foot", "ToeBase")]
            rows = skin_rows(a, np.flatnonzero(np.isin(owner, joints)))
            shoe = skin_batch(rows, (home[a.ids] @ a.inv)[None])[0] * self.px
            # Track a fixed patch under the toes, including when the heel rises.
            along = shoe[:, 2] - home[joints[0], 2, 3] * self.px
            weight = np.maximum(0.0, 1.4 - shoe[:, 1]) * (along > 4.55)
            self.assertGreater(weight.sum(), 0)
            weight /= weight.sum()
            for name, w in self.poses.items():
                t = self.clock[name]
                reverse = name in step.REVERSE
                lateral = name in (step.RIGHT, step.LEFT)
                phase = np.arange(len(w)) / self.samples
                if reverse:
                    phase = (step.PERIOD - step.STEPS - phase) % step.PERIOD
                first = (side == "Right") == lateral
                stance = phase <= step.PERIOD / 2 if first else phase >= step.PERIOD / 2
                v = skin_batch(rows, w[:, a.ids] @ a.inv) * self.px
                floor = v[:, :, 1].min(1)
                self.assertLess(abs(floor[stance]).max(), 0.002, (name, side))
                self.assertGreater(floor.max(), 1.7, (name, side))
                delta = np.einsum("ijk,j->ik", v, weight) - weight @ shoe
                # Add constant world travel around the guard pose, then
                # unwrap the single plant that spans the closing timestamp.
                distance = t[-1 - step.STEPS * self.samples] - t if reverse else t
                axis = 0 if lateral else 2
                delta[:, axis] += step.STRIDE * distance / t[-1]
                delta[:, axis] = (
                    delta[:, axis] + step.STRIDE / 2
                ) % step.STRIDE - step.STRIDE / 2
                self.assertLess(abs(delta[stance, ::2]).max(), 0.025, (name, side))

    @unittest.skipUnless(os.getenv("FOREST_STRIDE_DENSE"), "Enable triangle contacts")
    def test_triangles(self):
        check_clearance(self, self.actor, self.px, self.poses)


if __name__ == "__main__":
    unittest.main()
