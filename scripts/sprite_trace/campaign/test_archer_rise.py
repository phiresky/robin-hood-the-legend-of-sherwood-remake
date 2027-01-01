"""Check both sides of each Archer recovery and the actual interpolated skin."""

import os
import unittest
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

import archer_rise as motion
from archer_rise import falls, stance
from carryfit import subset
from greatsword_falls import grip_axis
from guard_restore_playback import read_tracks
from halberd import prop_scale
from leg_posture import orientation
from sprite_clock import game_keys
from test_archer_forward import check_bow, check_mesh, trace_errors
from test_greatsword_falls import check_other_clips, samples

# Lower tip, center, upper tip, arrow fletching. During the turn to load
# the bow, follow the arrow tops on the back instead of the bright helmet.
TARGETS = {
    "StandingUp": [
        [
            [-13.5463, 3.3583, 5.7979],
            [-3.7127, -1.3796, -15.2864],
            [10.5169, 7.2776, -32.2059],
            [-9.2276, 1.5505, -24.807],
        ],
        [
            [-17.4814, 0.207, 1.0978],
            [-5.2953, 11.3246, -15.9783],
            [13.2231, 25.581, -20.1645],
            [-8.2486, 23.0713, -14.8573],
        ],
        [
            [-14.2002, 3.8383, 5.0567],
            [-2.8952, 14.5412, -12.8693],
            [15.5171, 28.4948, -18.3447],
            [-8.0187, 26.2367, -10.5765],
        ],
        [
            [-13.9565, 5.7984, 3.1602],
            [-3.6125, 26.3529, -2.6889],
            [14.0802, 41.1895, 2.8375],
            [-8.876, 33.6876, 7.4536],
        ],
        [
            [-13.8941, 10.3459, -5.1816],
            [0.1788, 27.7096, 2.828],
            [17.6878, 32.7363, 18.0551],
            [-5.6392, 31.8277, 15.8913],
        ],
        [
            [-10.5732, 10.3871, -8.4541],
            [-2.3536, 28.3158, 4.7633],
            [12.6865, 33.9423, 22.2515],
            [-9.3951, 27.8578, 17.7106],
        ],
        [
            [-12.8324, 10.9414, -2.0931],
            [-3.4907, 32.6071, 0.558],
            [12.0309, 45.4021, 13.1701],
            [-9.2773, 38.7738, 12.0559],
        ],
        [
            [-12.2376, 16.0362, 1.0927],
            [-1.9864, 36.6474, -4.7201],
            [12.7216, 53.6143, 2.9933],
            [-8.9387, 47.2136, 1.5846],
        ],
    ],
    "StandingUpSword": [
        [
            [-5.5605, 1.9147, -28.2144],
            [0.9011, 8.5106, -6.3411],
            [13.6428, 2.1314, 12.6497],
            [-6.8518, 8.2952, -23.3048],
        ],
        [
            [-15.884, 21.2501, -2.1848],
            [4.7614, 17.1226, 8.7893],
            [25.122, 4.9849, 7.4404],
            [-8.6153, 22.9689, -14.8236],
        ],
        [
            [-18.3088, 22.1331, 5.2252],
            [3.7681, 17.6624, 12.7299],
            [23.8509, 6.1303, 7.4965],
            [-8.2822, 26.1953, -10.5955],
        ],
        [
            [-17.3577, 31.0019, 19.0914],
            [4.2549, 21.6929, 22.2438],
            [21.6201, 9.4676, 11.6282],
            [-8.7402, 33.9987, 7.6058],
        ],
        [
            [-4.5738, 27.1354, 33.2691],
            [10.2447, 12.397, 22.0046],
            [16.1714, 3.709, 0.7187],
            [-9.6059, 30.4162, 14.6713],
        ],
        [
            [8.2047, 22.1992, 32.6288],
            [11.8215, 12.9558, 11.0609],
            [8.019, 16.298, -12.1353],
            [-9.9968, 39.0699, 12.1956],
        ],
        [
            [-1.0935, 30.6313, 27.4547],
            [8.4449, 19.8192, 8.5916],
            [12.6313, 21.9697, -14.6795],
            [-9.0571, 47.6459, 1.5818],
        ],
        [
            [-13.1079, 35.7241, 16.8713],
            [7.9602, 27.5256, 9.6175],
            [18.7275, 14.0603, -6.7058],
            [-8.4226, 51.2191, -2.442],
        ],
        [
            [-19.1984, 40.3618, 24.7643],
            [1.8197, 35.755, 14.7288],
            [14.5368, 19.0633, 3.622],
            [-8.9732, 50.3132, 0.8621],
        ],
    ],
    "StandingUpBow": [
        [
            [-5.5605, 1.9147, -28.2144],
            [0.9011, 8.5106, -6.3411],
            [13.6428, 2.1314, 12.6497],
            [-6.8518, 8.2952, -23.3048],
        ],
        [
            [-15.884, 21.2501, -2.1848],
            [4.7614, 17.1226, 8.7893],
            [25.122, 4.9849, 7.4404],
            [-8.6153, 22.9689, -14.8236],
        ],
        [
            [-18.3088, 22.1331, 5.2252],
            [3.7681, 17.6624, 12.7299],
            [23.8509, 6.1303, 7.4965],
            [-8.2822, 26.1953, -10.5955],
        ],
        [
            [-17.3577, 31.0019, 19.0914],
            [4.2549, 21.6929, 22.2438],
            [21.6201, 9.4676, 11.6282],
            [-8.7402, 33.9987, 7.6058],
        ],
        [
            [-4.5738, 27.1354, 33.2691],
            [10.2447, 12.397, 22.0046],
            [16.1714, 3.709, 0.7187],
            [-9.6059, 30.4162, 14.6713],
        ],
        [
            [8.2047, 22.1992, 32.6288],
            [11.8215, 12.9558, 11.0609],
            [8.019, 16.298, -12.1353],
            [-9.9968, 39.0699, 12.1956],
        ],
        [
            [-1.0935, 30.6313, 27.4547],
            [8.4449, 19.8192, 8.5916],
            [12.6313, 21.9697, -14.6795],
            [-9.0571, 47.6459, 1.5818],
        ],
        [
            [-13.2014, 47.2638, 15.3229],
            [4.1373, 31.0901, 16.5378],
            [23.2323, 22.5451, 5.31],
            [-3.88, 52.2113, -9.3027],
        ],
        [
            [-15.4954, 46.2055, 13.4539],
            [1.715, 30.1005, 16.3049],
            [21.3606, 21.0666, 6.5001],
            [-0.1064, 50.9119, -12.6612],
        ],
        [
            [-18.1923, 45.0177, 13.6909],
            [-0.7684, 29.4385, 17.8615],
            [19.5492, 20.6243, 9.3056],
            [4.0789, 50.87, -10.66],
        ],
        [
            [-20.7325, 42.7524, 13.8306],
            [-2.5969, 28.2653, 18.8229],
            [18.497, 20.5632, 11.1144],
            [7.9245, 50.715, -6.9713],
        ],
    ],
}


class Controls(unittest.TestCase):
    def test_clocks_and_holds(self):
        for name, record in motion.controls().items():
            t, body, fingers = motion.rows(record, name)
            self.assertEqual(len(body), len(t))
            if name != motion.UPRIGHT:
                np.testing.assert_array_equal(fingers[:, 0], 1)
                fingers[0, 0] = 0
                with self.assertRaises(ValueError):
                    motion.rows({**record, "fingers": fingers}, name)
            with self.assertRaises(ValueError):
                motion.rows({**record, "ticks": t[::-1]}, name)

    def test_transfer(self):
        t = np.linspace(20, 25, 1001)
        stations, holds, (thumb, distance) = motion.hands(motion.GUARD, t)
        np.testing.assert_allclose(stations[0, 0], falls.GRIP)
        np.testing.assert_allclose(stations[-1], stance.STATIONS)
        np.testing.assert_array_equal(holds[:, 0], 1.0)
        np.testing.assert_array_equal(holds[[0, -1], 1], [0.0, 1.0])
        self.assertTrue(np.all(np.diff(stations[:, 0]) >= -1.0e-10))
        self.assertTrue(np.all(np.diff(distance) <= 1.0e-10))
        self.assertTrue(np.all(thumb[distance < 1.6] > 0.999))
        self.assertAlmostEqual(distance[-1], 0.0)


@unittest.skipUnless(os.getenv("ARCHER_RISE"), "Set ARCHER_RISE to the fitted bank")
class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.actor, cls.doc = subset(
            Path(os.environ["ARCHER_RISE"]), tuple(motion.ACTIONS)
        )
        cls.clips = {c["name"]: c for c in cls.doc["animations"]}
        cls.px = prop_scale(cls.actor, "Archer00")
        cls.steps = int(os.getenv("ARCHER_STEPS", "1"))
        cls.frames = {
            name: samples(cls.actor, cls.clips[name], cls.steps)
            for name in motion.ACTIONS
        }

    @unittest.skipUnless(os.getenv("ARCHER_STANCE"), "Set ARCHER_STANCE for comparison")
    def test_unrelated_clips(self):
        check_other_clips(
            self,
            Path(os.environ["ARCHER_STANCE"]),
            self.actor,
            self.doc,
            motion.ACTIONS,
        )

    def test_joins(self):
        for name, start, end in (
            (motion.UPRIGHT, falls.REST, stance.UPRIGHT),
            (motion.GUARD, falls.HELD, stance.READY),
            (motion.DRAW, "BeingUnconsciousBow", None),
        ):
            _, a, _ = read_tracks(self.actor, self.clips[name])
            for i, adjacent in [(0, start), (-1, end)]:
                if adjacent is None:
                    continue
                _, b, _ = read_tracks(self.actor, self.clips[adjacent])
                self.assertEqual(a.keys(), b.keys())
                for key in a:
                    v = a[key][i]
                    other = b[key][0]
                    if key[1] == "rotation" and v @ other < 0:
                        v = -v
                    np.testing.assert_array_equal(
                        v, other, err_msg=f"{name} {adjacent} {key}"
                    )

    def test_common_motion(self):
        t, w = self.frames[motion.GUARD]
        other, y = self.frames[motion.DRAW]
        through = t <= motion.BRANCH / 25 + 1.0e-6
        mask = other <= motion.BRANCH / 25 + 1.0e-6
        np.testing.assert_array_equal(t[through], other[mask])
        np.testing.assert_array_equal(w[through], y[mask])

    def test_native_markers(self):
        for name, targets in TARGETS.items():
            c = self.clips[name]
            t = read_tracks(self.actor, c)[0]
            I = game_keys(c["extras"], t)[:-1] * self.steps
            world = self.frames[name][1][I]
            errors = trace_errors(self.actor, world, self.px, np.asarray(targets))
            self.assertLess(errors[:, :3].mean(), 1.72, name)
            self.assertLess(errors[:, :3].max(), 5.3, name)
            # The quiver is under the body in the opening pose.
            self.assertLess(errors[1:, 3].max(), 1.75, name)
            self.assertLess(errors[0, 3], 6.5, name)

    def test_planted_steps(self):
        plants = {
            motion.UPRIGHT: [("Left", 4, 23), ("Right", 23, 25)],
            motion.GUARD: [("Left", 4, 20), ("Right", 20, 23), ("Left", 23, 25)],
            motion.DRAW: [
                ("Left", 4, 20),
                ("Right", 20, 22),
                ("Left", 22, 25),
                ("Right", 25, 29),
                ("Left", 27, 29),
            ],
        }
        for name, legs in plants.items():
            t, w = self.frames[name]
            for side, start, end in legs:
                idx = (25 * t >= start - 1.0e-5) & (25 * t <= end + 1.0e-5)
                self.assertGreater(idx.sum(), 5)
                p = w[idx, self.actor.names[side + "Foot"], :3, 3] * self.px
                self.assertLess(np.ptp(p, axis=0).max(), 0.22, (name, side, start))

    def test_grip_and_string(self):
        for name, (seconds, w) in self.frames.items():
            check_bow(self, self.actor, w, self.px, name, False)
            if name == motion.UPRIGHT:
                continue
            for part in (motion.COMMON, name):
                early = 25 * seconds <= motion.BRANCH + 1.0e-6
                I = early if part == motion.COMMON else ~early
                t = np.clip(25 * seconds[I], *motion.INTERVALS[part])
                station, hold, take = motion.hands(part, t)
                for j, side in enumerate(("Left", "Right")):
                    held = hold[:, j] == 1
                    if not np.any(held):
                        continue
                    rows = w[I][held]
                    b = rows[:, self.actor.names["Bow"]]
                    pose = np.c_[
                        b[:, :3, 3] * self.px,
                        Rotation.from_matrix(orientation(b)).as_quat(),
                    ]
                    center, axis = stance.contact(
                        pose,
                        station[held, j],
                        side,
                        self.px,
                        sliding=j == 0 and take is not None,
                    )
                    h = orientation(rows[:, self.actor.names[side + "Hand"]])
                    direction = h @ grip_axis(self.actor, side)
                    pos = rows[:, self.actor.names[side + "Grasp"], :3, 3] * self.px
                    if take is not None and j == 1:
                        bind = orientation(
                            self.actor.transforms()[self.actor.names["RightHand"]]
                        )
                        pos -= take[1][held, None] * (
                            h @ np.linalg.solve(bind, [0.0, 1.0, 0.0])
                        )
                    gap = np.linalg.norm(pos - center, axis=1)
                    tilt = np.linalg.norm(direction - axis, axis=1)
                    self.assertLess(gap.max(), 0.014, (part, side))
                    self.assertLess(tilt.max(), 0.004, (part, side))

    def test_floor_and_clearance(self):
        for name, (_, world) in self.frames.items():
            with self.subTest(name=name):
                check_mesh(self, self.actor, world, self.px, name, carried_support=True)
