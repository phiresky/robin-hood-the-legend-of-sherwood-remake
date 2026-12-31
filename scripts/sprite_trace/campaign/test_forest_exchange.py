"""Check Robin's short staff strikes, parries and the guard joins."""

import os
import unittest

import numpy as np
from scipy.spatial.transform import Rotation

import forest_combat as combat
import forest_exchange as exchange
from forest_guard import GUARD
from guard_restore_playback import read_tracks
from john_gait import SIDES
from sprite_clock import game_keys
from test_forest_combat import StaffMotion

# Centers in pixels and signed shaft axes from the sixteen game views.
OPENING = [0.646, 37.08774, 19.48884, 0.61801, -0.61677, -0.4875]
# Locations of the far and near hand peaks on the shaft in game pixels.
# Includes the guard. Use distinct poses in control order.
GRIPS = {
    59: [[18.25, 0.75], [14.25, 0.75], [11, 0.5], [10.25, 0.5], [19.25, 0.75]],
    60: [[18.25, 0.75], [19.5, 0.25], [20.25, 0.75], [11.75, 0], [15.75, 1]],
    61: [[18.25, 0.75], [21.5, 0.5], [23.5, 0], [26, 0], [23.75, 0]],
    62: [[18.25, 0.75], [20.5, 0.75], [23, 0.25], [26.75, 0.25], [21.25, 0.5]],
    63: [[18.25, 0.75], [14.5, 1], [11.5, 0], [10.75, 0.5], [18.75, 0.25]],
    64: [[18.25, 0.75], [19.75, 0.75], [20.5, 0.75], [12.5, 0.25], [16.5, 0.25]],
    65: [[18.25, 0.75], [21.25, 0.25], [19.5, -0.25], [21.5, 0.5]],
    66: [[18.25, 0.75], [20.75, 0.5], [21.25, 0.5], [21.5, 0.5]],
}
LINES = {
    59: [
        [-10.3195, 47.03755, 9.07381, 0.51383, -0.53594, 0.66988],
        [-4.29698, 37.97619, 22.07145, 0.73587, -0.63171, -0.24379],
        [7.62338, 27.12654, 24.982, 0.21416, -0.30515, -0.92791],
        [-1.57261, 33.22922, 20.5654, 0.7213, -0.43075, -0.54239],
    ],
    60: [
        [2.27847, 37.7815, 20.9582, 0.51692, -0.43844, -0.73524],
        [-10.69468, 36.02172, 21.0687, 0.98843, -0.15062, 0.018],
        [-18.94694, 32.54776, 13.51462, 0.52405, 0.01124, 0.85161],
        [-10.63661, 35.97428, 19.16264, 0.92624, -0.32259, 0.195],
    ],
    63: [
        [-8.7124, 46.10431, 11.92192, 0.46217, -0.66372, 0.58811],
        [-2.74865, 32.31817, 25.08667, 0.62742, -0.65593, -0.41963],
        [7.01796, 16.02203, 24.38317, 0.18741, 0.03428, -0.98168],
        [-0.85006, 29.17573, 21.69903, 0.67324, -0.39642, -0.62418],
    ],
    64: [
        [3.20405, 35.338, 22.06974, 0.4755, -0.39052, -0.78828],
        [-8.97209, 33.65956, 23.16298, 0.93754, -0.34564, -0.03935],
        [-16.66469, 33.87981, 16.78753, 0.44468, -0.49333, 0.74758],
        [-9.21241, 34.8172, 20.37245, 0.85598, -0.50339, 0.11786],
    ],
    61: [
        [-3.37372, 39.36212, 18.92531, 0.68516, -0.67771, -0.26694],
        [-5.56667, 41.9105, 17.12192, 0.66719, -0.74263, -0.05788],
        [-8.69621, 44.18246, 13.6064, 0.58706, -0.75555, 0.2907],
        [-4.94102, 41.01566, 18.19543, 0.7139, -0.69735, -0.06362],
    ],
    62: [
        [-2.13115, 34.46124, 21.10348, 0.74799, -0.29306, -0.59551],
        [-5.11985, 31.37443, 21.84175, 0.83276, 0.09689, -0.54509],
        [-8.30319, 28.69031, 21.59024, 0.79243, 0.48625, -0.36824],
        [-2.10011, 35.16876, 22.36854, 0.72837, -0.22097, -0.64857],
    ],
    65: [
        [-1.18434, 32.79121, 21.79777, 0.613, -0.66634, -0.42452],
        [-3.74984, 30.13564, 23.46313, 0.57115, -0.72813, -0.37897],
        [-9.68862, 23.24017, 15.02426, 0.78131, -0.59006, 0.20342],
    ],
    66: [
        [-2.31093, 29.49184, 21.70266, 0.76582, -0.23664, -0.59793],
        [-4.6917, 20.59444, 21.77738, 0.84105, 0.17219, -0.51282],
        [-6.16628, 12.49586, 19.4211, 0.89455, 0.37055, -0.24994],
    ],
}


class ExchangeControls(unittest.TestCase):
    def test_slide_follows_both_sprite_grips(self):
        for name, controls in exchange.controls().items():
            with self.subTest(name):
                grip = np.array(controls["grip"])
                self.assertEqual(tuple(SIDES), ("Left", "Right"))
                self.assertLess(np.ptp(grip[:, 1]), 0.01)
                self.assertLess(abs(grip[0, 1]), 0.2)
                # The right hand pivots in place at the center band. Its
                # bright thumb can move a pixel either way around the band.
                # The sliding left palm follows the other measured peak.
                target = np.array(GRIPS[exchange.ACTIONS[name]])
                np.testing.assert_allclose(grip[:, 0], target[:, 0], atol=1.0)
                # The band center is itself sampled at quarter-pixel steps.
                np.testing.assert_allclose(grip[:, 1], target[:, 1], atol=1.25)
                if name.startswith("Parrying"):
                    np.testing.assert_allclose(
                        grip[:, 0] - grip[:, 1], target[:, 0] - target[:, 1], atol=1.0
                    )

    def test_sling_rotates_about_the_studs_in_spine_space(self):
        motion = np.zeros((15, 6))
        motion[[7, 10], 0] = 0.5
        motion[[7, 10], 5] = 90
        data = {"pivot": [1.0, 0.0, 0.0], "motion": motion}
        pos = "Quiver mount", "translation"
        rot = "Quiver mount", "rotation"
        first = {
            pos: np.array([[8.0, 0.0, 0.0]]),
            rot: Rotation.from_euler("x", 45, degrees=True).as_quat()[None],
        }
        tr = {}
        combat.sling(first, tr, 25, data, exchange.TICKS)
        np.testing.assert_allclose(tr[pos][[3, 4]], [[6, 4, 0]] * 2, atol=1e-8)
        np.testing.assert_allclose(tr[pos][[0, -1]], [[8, 0, 0]] * 2, atol=1e-8)
        turn = Rotation.from_quat(tr[rot][3])
        np.testing.assert_allclose(turn.apply([1.0, 0.0, 0.0]), [0, 1, 0], atol=1e-8)
        for k in (0, 7, 10, 14):
            changed = motion.copy()
            changed[k, 1] = 0.01
            with self.assertRaises(ValueError):
                combat.sling(first, tr, 25, {**data, "motion": changed}, exchange.TICKS)

    def test_six_frame_clock_with_contact_on_the_repeat(self):
        for name, action_id in exchange.ACTIONS.items():
            frames = [[n - 1, 0, 0] for n in (2, 3, 2, 3, 2, 2)]
            source = {
                "actionId": action_id,
                "actionDone": 4,
                "loop": False,
                "frames": frames,
            }
            exchange.check_clock(name, source)
            for key, value in (
                ("loop", True),
                ("actionId", 54),
                ("actionDone", 3),
                ("frames", frames[:-1]),
            ):
                with self.assertRaises(ValueError):
                    exchange.check_clock(name, {**source, key: value})
            frames[-1][1] = 4
            with self.assertRaises(ValueError):
                exchange.check_clock(name, source)

    def test_staff_and_joints_repeat(self):
        data = exchange.controls()
        self.assertEqual(data.keys(), exchange.ACTIONS.keys())
        for name, controls in data.items():
            order = exchange.sequence(name)
            origin, hips, pole, joints, knees, pitch = combat.curves(
                controls, order, exchange.TICKS
            )
            for track in (origin, hips, pole, *joints.values(), knees, pitch):
                np.testing.assert_allclose(track[[0, 3]], track[[6, 4]], atol=1e-6)
                if exchange.ACTIONS[name] in (65, 66):
                    np.testing.assert_allclose(track[2], track[5], atol=1e-6)
            with self.assertRaises(ValueError):
                combat.curves(
                    {**controls, "hips": controls["hips"][:-1]}, order, exchange.TICKS
                )

    def test_bad_path_cannot_move_a_native_shaft(self):
        data = next(iter(exchange.controls().values()))
        n = len(data["staff"])
        order = [0, 1, 2, 3, 3, n - 1, 0]
        bad = [[i, [0.25] * 6, [0] * 12, [0] * 12] for i in [0, 14]]
        with self.assertRaises(ValueError):
            combat.curves({**data, "swing": bad}, order, exchange.TICKS)


@unittest.skipUnless(
    os.getenv("FOREST_EXCHANGE"), "Set FOREST_EXCHANGE to the staff GLB"
)
class ExchangePlayback(StaffMotion, unittest.TestCase):
    variable = "FOREST_EXCHANGE"
    previous = "FOREST_BEFORE_EXCHANGE"
    actions = tuple(exchange.ACTIONS)
    # The heel has a small shin weight. Allow a vertical adjustment of
    # a fraction of a millimeter while the planted boot stays in place.
    boot_height_tolerance = 0.01

    def check_slide(self, name, side, station):
        ticks = np.clip(self.clock[name] * 25, 0, exchange.TICKS[-1])
        target = combat.channel(
            exchange.controls()[name]["grip"], exchange.sequence(name), ticks, 2
        )
        np.testing.assert_allclose(station, target[:, SIDES.index(side)], atol=0.03)

    def test_guard_and_original_event(self):
        _, guard, _ = read_tracks(self.actor, self.clips[GUARD])
        for name in self.actions:
            clip = self.clips[name]
            exchange.check_clock(name, clip["extras"])
            times, tracks, mode = read_tracks(self.actor, clip)
            self.assertEqual(set(mode.values()), {"LINEAR"})
            ix = game_keys(clip["extras"], times)
            np.testing.assert_array_equal(
                times[ix], (exchange.TICKS / 25).astype("<f4")
            )
            self.assertEqual(tracks.keys(), guard.keys())
            for key, values in tracks.items():
                anchor = guard[key][0]
                ends = values[[0, -1]].copy()
                if key[1] == "rotation":
                    ends[(ends @ anchor) < 0] *= -1
                    self.assertTrue(
                        ((values[:-1] * values[1:]).sum(1) > 0).all(), (name, key)
                    )
                np.testing.assert_array_equal(
                    ends, np.tile(anchor, (2, 1)), err_msg=f"{name} {key}"
                )
            native = self.poses[name][ix * self.samples]
            np.testing.assert_allclose(native[3], native[4], atol=2e-6)
            if exchange.ACTIONS[name] in (65, 66):
                np.testing.assert_allclose(native[2], native[5], atol=2e-6)

    def test_measured_staff_lines(self):
        for name, action_id in exchange.ACTIONS.items():
            with self.subTest(name):
                expected = np.array([OPENING, *LINES[action_id]])
                lines = expected[exchange.sequence(name)[:-1]]
                self.check_lines(name, exchange.TICKS[:-1], lines, 0.3)

    def test_limb_turns(self):
        for name in self.actions:
            times, tr, _ = read_tracks(self.actor, self.clips[name])
            for side in ("Right", "Left"):
                for part in ("UpLeg", "Leg", "Foot", "Arm", "ForeArm", "Hand"):
                    r = Rotation.from_quat(tr[side + part, "rotation"])
                    step = np.degrees((r[:-1].inv() * r[1:]).magnitude())
                    speed = step / np.diff(times)
                    self.assertLess(speed.max(), 1300, (name, side, part))
                    self.assertLess(max(step[0], step[-1]), 0.5, (name, side, part))


if __name__ == "__main__":
    unittest.main()
