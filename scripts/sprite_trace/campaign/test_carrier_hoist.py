"""Motion, timing and optional exported-pair checks for the two carriers."""

import os
import unittest
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

import carrier_hoist as hoist
from carrier_contacts import Pair, common_clock
from carrier_hoist import HOLD, LOWER, RAISE, WALK
from carrier_stride import reachable, stride_targets
from guard_restore_playback import read_tracks
from sprite_clock import game_keys
from sprite_origin import NAME
from stock_playback import world_matrices


def metadata(data, action):
    waits = data["frames"][action]
    extras = {"frames": [[wait] for wait in waits], "loop": action in (HOLD, WALK)}
    return extras, np.r_[0, np.cumsum(np.asarray(waits) + 1)] / 25


class CarrierClockTests(unittest.TestCase):
    def test_pair_includes_extra_knots_from_either_actor(self):
        a = np.array([0, 0.06, 0.12, 0.2])
        b = np.array([0, 0.08, 0.12, 0.2])
        np.testing.assert_allclose(
            common_clock(RAISE, a, b), [0, 0.03, 0.06, 0.07, 0.08, 0.1, 0.12, 0.16, 0.2]
        )
        np.testing.assert_allclose(
            common_clock(WALK, a, b[:2]), [0, 0.03, 0.06, 0.09, 0.12, 0.16, 0.2]
        )
        with self.assertRaises(ValueError):
            common_clock(LOWER, a, b[:-1])
        with self.assertRaises(ValueError):
            common_clock(HOLD, a, b)

    def test_origins_follow_native_frames_in_both_directions(self):
        controls = hoist.controls()
        self.assertEqual(set(controls), {"LittleJohn", "MerryManC"})
        for who, data in controls.items():
            origins = np.array(data["origins"])
            for name in hoist.ACTIONS:
                with self.subTest(who=who, action=name):
                    extras, times = metadata(data, name)
                    hoist.check_layout(name, extras, data)
                    if name in (RAISE, LOWER):
                        _, times, _ = hoist.clock(extras, times, hoist.STEPS)
                    result = hoist.registration(name, extras, times, data, 35)
                    if name in (RAISE, LOWER):
                        ref = origins if name == RAISE else origins[::-1]
                        result = result[game_keys(extras, times)]
                        np.testing.assert_allclose(result[:-1] * 35, ref, atol=1e-6)
                        np.testing.assert_array_equal(result[-1], result[-2])
                    else:
                        np.testing.assert_allclose(
                            result * 35,
                            np.tile(origins[-1], (len(times), 1)),
                            atol=1e-6,
                        )

    def test_controls_preserve_joint_lengths(self):
        for who, data in hoist.controls().items():
            n = len(data["frames"][RAISE])
            count = (n - 1) * hoist.STEPS + 1
            for key, size in (("upper", n), ("support", count)):
                for bone, values in data[key].items():
                    with self.subTest(who=who, bone=bone):
                        self.assertEqual(np.shape(values), (size, 4))
                        np.testing.assert_allclose(
                            np.linalg.norm(values, axis=1), 1, atol=1e-6
                        )

    def test_support_path_does_not_snap_the_wrist(self):
        for who, data in hoist.controls().items():
            hands = ["LeftHand", "RightHand"] if who == "LittleJohn" else ["LeftHand"]
            for name in hands:
                with self.subTest(who=who, joint=name):
                    q = Rotation.from_quat(data["support"][name])
                    steps = np.rad2deg((q[1:] * q[:-1].inv()).magnitude())
                    self.assertLess(steps.max(), 9 if who == "LittleJohn" else 12)

    def test_different_waits_cannot_reuse_measurements(self):
        for data in hoist.controls().values():
            extras, times = metadata(data, RAISE)
            extras["frames"][0][0] += 1
            with self.assertRaises(ValueError):
                hoist.check_layout(RAISE, extras, data)
            with self.assertRaises(ValueError):
                hoist.registration(RAISE, extras, times, {**data, "origins": []}, 35)


class CarrierPoseTests(unittest.TestCase):
    def test_john_turns_on_one_boot_at_a_time(self):
        offsets = hoist.pivot(np.arange(65) / 16)
        np.testing.assert_allclose(offsets[::16, :, 1], 0, atol=1e-12)
        np.testing.assert_allclose(offsets[::16, 0, 2], [0, -8.25, -8.25, -8.25, 0])
        np.testing.assert_allclose(offsets[::16, 1, 2], [0, 0, 5, 0, 0])
        np.testing.assert_allclose(offsets[:, :, 1].min(1), 0, atol=1e-12)

    def test_merry_man_steps_back_with_right_boot(self):
        offsets = hoist.brace(np.arange(33) / 16)
        np.testing.assert_equal(offsets[:, 0], 0)
        np.testing.assert_allclose(offsets[::16, 1, 2], [8, 0, 0])
        np.testing.assert_allclose(offsets[16:], 0, atol=1e-12)

    def test_staff_offsets_are_local(self):
        base = Rotation.from_euler("y", 90, degrees=True)
        tracks = {
            ("Staff", "rotation"): base.as_quat()[None],
            ("Staff", "translation"): np.zeros((1, 3)),
        }
        data = {"frames": {RAISE: [1, 1]}, "staff": [[1, -3, 0, 2]] * (hoist.STEPS + 1)}
        hoist.mount_staff(tracks, data, np.array([0.25]), 30)
        pos = tracks["Staff", "translation"][0]
        np.testing.assert_allclose(pos * 30, base.apply([1, 0, -3]))
        q = Rotation.from_quat(tracks["Staff", "rotation"][0])
        np.testing.assert_allclose(
            q.apply([0, 1, 0]), base.apply([0, 18, 2]) / np.hypot(18, 2), atol=1e-7
        )
        data["staff"].pop()
        with self.assertRaises(ValueError):
            hoist.mount_staff(tracks, data, np.array([0.5]), 30)

    def test_measured_walk_is_a_closed_cycle_with_a_planted_boot(self):
        for data in hoist.controls().values():
            rows = data["soles"]
            target = stride_targets(rows, len(rows), data["smoothing"])
            np.testing.assert_array_equal(target[0], target[-1])
            np.testing.assert_allclose(target[:, :, 1].min(axis=1), 0.04)
            self.assertGreater(target[:, :, 1].max(), 1)
            with self.assertRaises(ValueError):
                stride_targets(rows[:-1], len(rows), data["smoothing"])

    def test_limit_reach_horizontally_without_lifting_the_boot(self):
        leg = np.array([[[0.0, 20.0, 0.0], [0.0, 10.0, 4.0], [0.0, 1.0, 0.0]]])
        shift = np.array([[8.0, -1.0, 12.0]])
        eased = reachable(leg, shift)
        self.assertEqual(eased[0, 1], shift[0, 1])
        self.assertGreater(eased[0, 0], 0)
        self.assertLess(eased[0, 2], shift[0, 2])
        with self.assertRaises(ValueError):
            reachable(leg, np.array([[0.0, -5.0, 0.0]]))


@unittest.skipUnless(
    os.getenv("CARRIER_GLB_DIR"), "Set CARRIER_GLB_DIR to the three fitted GLBs"
)
class ExportTests(unittest.TestCase):
    def test_loaded_carry_rest_and_reverse(self):
        root = Path(os.environ["CARRIER_GLB_DIR"])
        for who in hoist.controls():
            pair = Pair(root / (who + ".glb"), root / "RobinHood.glb")
            with self.subTest(who=who):
                poses = {}
                native = {}
                for name in hoist.ACTIONS:
                    c = pair.clips[name]
                    t, tracks, _ = read_tracks(pair.actor, c)
                    self.assertIn((NAME, "translation"), tracks)
                    poses[name] = world_matrices(pair.actor, tracks)
                    native[name] = poses[name][game_keys(c["extras"], t)[:-1]]
                    np.testing.assert_allclose(
                        poses[name][-1],
                        poses[name][0 if c["extras"]["loop"] else -2],
                        atol=2e-6,
                    )
                np.testing.assert_allclose(
                    poses[RAISE][:-1], poses[LOWER][-2::-1], atol=3e-6
                )
                np.testing.assert_array_equal(native[LOWER][::-1], native[RAISE])
                np.testing.assert_array_equal(native[HOLD], native[RAISE][-1:])
                for key in ("Spine", "LeftHand", "RightHand", pair.equipment, NAME):
                    node = pair.actor.names[key]
                    upright = poses[HOLD][0, node]
                    np.testing.assert_allclose(
                        poses[WALK][:, node],
                        np.broadcast_to(upright, poses[WALK][:, node].shape),
                        atol=2e-6,
                    )


if __name__ == "__main__":
    unittest.main()
