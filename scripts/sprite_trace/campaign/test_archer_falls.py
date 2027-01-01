"""Check both backward Archer falls, including the actual GLB interpolation."""

import os
import unittest
from pathlib import Path

import numpy as np

import archer_falls as motion
import archer_forward as forward
from carryfit import subset
from guard_restore_playback import read_tracks
from halberd import prop_scale
from sprite_clock import game_keys
from test_archer_forward import check_bow, check_mesh, trace_errors
from test_greatsword_falls import check_other_clips, samples

# Triangulated lower tip, grip, upper tip and fletching. The fourth
# marker can be hidden behind the head or shoulders during the roll.
TARGETS = {
    "FallingBackUpright": [
        [
            [-11.7926, 22.5216, -7.2029],
            [3.8189, 40.405, -7.6111],
            [17.8206, 53.9702, 5.94],
            [-3.7171, 51.9885, -1.8197],
        ],
        [
            [-11.205, 18.131, -2.4687],
            [3.3858, 34.2307, -12.0398],
            [17.013, 53.0604, -7.1984],
            [-4.1961, 46.9543, -11.927],
        ],
        [
            [-11.1986, 14.5303, 0.5355],
            [0.6438, 28.8885, -14.2055],
            [14.9124, 47.8391, -15.1944],
            [-6.9286, 41.3323, -14.0194],
        ],
        [
            [-11.1314, 8.9064, -0.0936],
            [0.3602, 22.801, -15.5396],
            [14.5733, 41.7235, -17.4426],
            [-6.8478, 34.9725, -16.8256],
        ],
        [
            [-10.3202, -1.0516, 4.7856],
            [0.7624, 2.9118, -15.834],
            [14.435, 18.3353, -27.6184],
            [-7.148, 11.5606, -23.4631],
        ],
        [
            [-10.2192, 3.6772, 6.4033],
            [-0.2408, -1.6071, -14.4823],
            [13.9733, 6.6726, -31.6025],
            [-8.5754, 1.0788, -24.6109],
        ],
        [
            [-13.5463, 3.3583, 5.7979],
            [-3.7127, -1.3796, -15.2864],
            [10.5169, 7.2776, -32.2059],
            [-9.2276, 1.5505, -24.807],
        ],
    ],
    "FallingBackSword": [
        [
            [-5.8699, 41.6487, 21.4116],
            [7.0627, 24.6735, 11.0055],
            [19.5769, 19.2849, -8.4381],
            [-3.8897, 51.8442, -1.8024],
        ],
        [
            [1.0859, 39.6112, 22.8518],
            [11.5636, 23.4226, 9.0009],
            [16.0344, 17.4562, -13.5404],
            [-4.5036, 46.6305, -11.8193],
        ],
        [
            [-4.9433, 44.9302, 12.8422],
            [8.8585, 25.7707, 10.368],
            [18.473, 10.965, -5.5081],
            [-6.9268, 41.3765, -14.0139],
        ],
        [
            [-9.205, 44.9937, -1.5605],
            [6.1893, 30.65, 9.4381],
            [20.1562, 11.6673, 6.5608],
            [-6.5662, 34.9921, -16.7094],
        ],
        [
            [-11.9174, 24.2754, -17.3574],
            [3.7663, 22.4383, 0.3723],
            [20.361, 8.4098, 9.9387],
            [-7.8004, 11.2487, -23.6971],
        ],
        [
            [-9.8573, 7.0667, -24.6632],
            [2.1043, 13.3735, -5.148],
            [18.2351, 6.0766, 10.6713],
            [-5.1287, 7.0712, -21.4671],
        ],
        [
            [-5.5605, 1.9147, -28.2144],
            [0.9011, 8.5106, -6.3411],
            [13.6428, 2.1314, 12.6497],
            [-6.8518, 8.2952, -23.3048],
        ],
    ],
    "BeingDeadFallenBack": [
        [
            [-14.6923, 6.4701, 5.7425],
            [-5.1125, -0.8569, -14.7084],
            [9.214, 5.4818, -32.5485],
            [-9.8161, 1.6238, -24.2816],
        ]
    ],
    "BeingDeadFallenBackSword": [
        [
            [-5.5156, 1.549, -28.0526],
            [0.8557, 8.1946, -6.1679],
            [13.6232, 1.9205, 12.8406],
            [-8.2712, 8.824, -23.973],
        ]
    ],
}


class Controls(unittest.TestCase):
    def test_held_bow_and_unique_fatal_poses(self):
        data = motion.controls()
        self.assertEqual(set(data), set(TARGETS))
        for name, targets in TARGETS.items():
            n = 1 if len(targets) == 1 else 2 * motion.END + 1
            body, fingers = forward.rows(data[name], n)
            self.assertEqual(len(body), n)
            if name in (motion.ARMED, motion.FLAT):
                np.testing.assert_array_equal(fingers[:, 0], 1.0)
        for name, flat in ((motion.UPRIGHT, motion.DEAD), (motion.ARMED, motion.FLAT)):
            self.assertNotEqual(data[name]["hips"][-1], data[flat]["hips"][0])

    def test_shared_clocks_and_missing_poses(self):
        for name, (_, base) in motion.TWINS.items():
            self.assertEqual(motion.ACTIONS[name][1], motion.ACTIONS[base][1])
        with self.assertRaises(ValueError):
            motion.motions(None, {}, 1.0, {})


@unittest.skipUnless(os.getenv("ARCHER_FALLS"), "Set ARCHER_FALLS to the fitted bank")
class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.actor, cls.doc = subset(
            Path(os.environ["ARCHER_FALLS"]), tuple(motion.ACTIONS)
        )
        cls.clips = {c["name"]: c for c in cls.doc["animations"]}
        cls.px = prop_scale(cls.actor, "Archer00")
        cls.steps = int(os.getenv("ARCHER_STEPS", "1"))
        cls.frames = {
            name: samples(cls.actor, cls.clips[name], cls.steps)
            for name in motion.ACTIONS
        }

    @unittest.skipUnless(
        os.getenv("ARCHER_FORWARD"), "Set ARCHER_FORWARD for comparison"
    )
    def test_unrelated_clips(self):
        check_other_clips(
            self,
            Path(os.environ["ARCHER_FORWARD"]),
            self.actor,
            self.doc,
            motion.ACTIONS,
        )

    def test_shared_motion_and_holds(self):
        for name, (number, base) in motion.TWINS.items():
            self.assertEqual(self.clips[name]["extras"]["actionId"], number)
            for x, y in zip(self.frames[name], self.frames[base], strict=True):
                np.testing.assert_array_equal(x, y)
        for name, hold in ((motion.UPRIGHT, motion.REST), (motion.ARMED, motion.HELD)):
            landing = read_tracks(self.actor, self.clips[name])[1]
            rest = read_tracks(self.actor, self.clips[hold])[1]
            self.assertEqual(landing.keys(), rest.keys())
            for key, values in rest.items():
                np.testing.assert_array_equal(
                    values, np.broadcast_to(landing[key][-1], values.shape)
                )

    def test_native_markers(self):
        for name, targets in TARGETS.items():
            c = self.clips[name]
            t = read_tracks(self.actor, c)[0]
            I = game_keys(c["extras"], t)[:-1] * self.steps
            world = self.frames[name][1][I]
            errors = trace_errors(self.actor, world, self.px, np.asarray(targets))
            self.assertLess(errors[:, :3].mean(), 3.2 if len(I) == 1 else 1.85, name)
            self.assertLess(errors[:, :3].max(), 5.5, name)
            self.assertLess(errors[:5, 3].mean(), 2.4 if len(I) > 1 else 7.0, name)

    def test_planted_right_boot(self):
        for name in (motion.UPRIGHT, motion.ARMED):
            t, world = self.frames[name]
            planted = (
                world[t * 25 <= 9.5, self.actor.names["RightFoot"], :3, 3] * self.px
            )
            self.assertGreater(len(planted), 15)
            drift = np.ptp(planted[:, [0, 2]], axis=0)
            self.assertLess(np.linalg.norm(drift), 0.12, (name, drift))

    def test_grip_and_string(self):
        for name in TARGETS:
            check_bow(
                self,
                self.actor,
                self.frames[name][1],
                self.px,
                name,
                name in (motion.ARMED, motion.FLAT),
                motion.GRIP,
            )

    def test_floor_and_clearance(self):
        for name in TARGETS:
            with self.subTest(name=name):
                check_mesh(
                    self,
                    self.actor,
                    self.frames[name][1],
                    self.px,
                    name,
                    carried_support=True,
                )
