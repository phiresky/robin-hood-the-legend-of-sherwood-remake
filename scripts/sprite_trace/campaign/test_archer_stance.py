"""Check both Archer grips and the planted, reversible waiting cycles."""

import os
import unittest
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

import archer_stance as motion
from archer_restore_wood import DEPTH, TIP
from carryfit import subset
from greatsword_falls import grip_axis
from guard_restore_playback import read_tracks
from halberd import prop_scale
from leg_posture import orientation
from sprite_clock import game_keys
from test_archer_forward import check_bow, check_mesh, trace_errors
from test_greatsword_falls import check_other_clips, samples

# Independent locations of both tips, the grip and the fletching from
# the sixteen sprite views of each distinct pose.
TARGETS = {
    "WaitingUpright": [
        [
            [-10.9596, 22.3605, 4.5421],
            [0.116, 38.5462, -8.8388],
            [14.015, 57.7816, -8.1191],
            [-7.7648, 50.9057, -8.8907],
        ],
        [
            [-10.9553, 22.4093, 4.812],
            [0.0538, 38.4755, -8.7665],
            [13.9983, 57.6853, -8.2878],
            [-7.9233, 50.8437, -9.2596],
        ],
        [
            [-10.8849, 22.4633, 5.0083],
            [0.0047, 38.4362, -8.775],
            [14.0495, 57.5776, -8.5546],
            [-7.7028, 50.7661, -9.2662],
        ],
        [
            [-10.7584, 22.6592, 5.1444],
            [0.1225, 38.5059, -8.7905],
            [14.2263, 57.6051, -8.7564],
            [-8.0812, 50.2981, -9.1203],
        ],
    ],
    "WaitingSword": [
        [
            [-19.2051, 40.3723, 24.7321],
            [1.8407, 35.7395, 14.7669],
            [14.5309, 19.0726, 3.5923],
            [-8.9265, 50.367, 0.8943],
        ],
        [
            [-18.851, 40.3132, 24.8935],
            [2.008, 35.8033, 14.4887],
            [14.5165, 19.2483, 2.9487],
            [-8.9421, 50.245, 0.624],
        ],
        [
            [-18.5163, 40.3344, 25.528],
            [2.0345, 36.1125, 14.4132],
            [14.468, 19.6512, 2.6603],
            [-9.0907, 50.3039, 0.5055],
        ],
        [
            [-18.4475, 40.4785, 25.6838],
            [2.0899, 36.3876, 14.4954],
            [14.2589, 20.282, 1.9966],
            [-9.2819, 50.2022, 0.3421],
        ],
    ],
}


class Controls(unittest.TestCase):
    def test_curved_limb(self):
        px = 32.0
        y = np.linspace(
            -TIP * px * motion.forward.BOW[1], TIP * px * motion.forward.BOW[1], 117
        )
        z, slope = motion.limb(y, px)
        self.assertAlmostEqual(z[0], -DEPTH * px * motion.forward.BOW[2])
        np.testing.assert_allclose(z, z[::-1], atol=1e-10)
        np.testing.assert_array_equal(z[abs(y) < 3.0], 0.0)
        delta = 1.0e-5
        a = motion.limb(y + delta, px)[0]
        b = motion.limb(y - delta, px)[0]
        np.testing.assert_allclose(slope, (a - b) / (2 * delta), atol=1.0e-7)

    def test_smooth_turn_and_repeat(self):
        times = np.r_[0, np.cumsum([1 + d for d, _, _ in motion.CYCLE])]
        for name, record in motion.controls().items():
            data, fingers = motion.breathing(record, times)
            source, f = motion.forward.rows(record, 4)
            np.testing.assert_allclose(data, source[motion.ORDER], atol=1.0e-10)
            np.testing.assert_allclose(fingers, f[motion.ORDER], atol=1.0e-10)
            if name == motion.READY:
                np.testing.assert_array_equal(fingers, 1.0)

    def test_grip_projection(self):
        bow = np.c_[
            [[3.0, 1.0, -4.0], [-1.0, 5.0, 8.0]],
            Rotation.from_rotvec([[1.0, 0.0, 0.32], [-0.6, 0.33, 1.0]]).as_quat(),
        ]
        positions, axis = motion.contact(bow, [0.0, 0.0], "Left", 32.0)
        np.testing.assert_array_equal(positions, bow[:, :3])
        np.testing.assert_allclose(
            axis, -Rotation.from_quat(bow[:, 3:]).as_matrix()[:, :, 1]
        )


def check_contact(test, actor, world, px, side, station):
    wood = world[:, actor.names["Bow"]]
    rotation = orientation(wood)
    p = world[:, actor.names[side + "Grasp"], :3, 3]
    point = (p - wood[:, :3, 3]) * px
    pin = np.einsum("ni,nij->nj", point, rotation)
    tangent = orientation(world[:, actor.names[side + "Hand"]]) @ grip_axis(actor, side)
    axis = np.einsum("ni,nij->nj", tangent, rotation)
    y = np.broadcast_to(station, (len(world),))
    z, dz = motion.limb(y, px)
    target = np.c_[y * 0, y, z]
    normal = np.c_[y * 0, np.ones_like(y), dz] / np.hypot(dz, 1)[:, None]
    error = np.linalg.norm(pin - target, axis=1)
    tilt = np.linalg.norm(axis - normal * (-1 if side == "Left" else 1), axis=1)
    test.assertLess(error.max(), 0.021, side)
    test.assertLess(tilt.max(), 0.004, side)


@unittest.skipUnless(os.getenv("ARCHER_STANCE"), "Set ARCHER_STANCE to the fitted bank")
class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.actor, cls.doc = subset(
            Path(os.environ["ARCHER_STANCE"]), tuple(motion.ACTIONS)
        )
        cls.clips = {c["name"]: c for c in cls.doc["animations"]}
        cls.px = prop_scale(cls.actor, "Archer00")
        cls.steps = int(os.getenv("ARCHER_STEPS", "1"))
        cls.frames = {
            name: samples(cls.actor, cls.clips[name], cls.steps)
            for name in motion.ACTIONS
        }

    @unittest.skipUnless(os.getenv("ARCHER_FALLS"), "Set ARCHER_FALLS for comparison")
    def test_unrelated_clips(self):
        check_other_clips(
            self,
            Path(os.environ["ARCHER_FALLS"]),
            self.actor,
            self.doc,
            motion.ACTIONS,
        )

    def test_cycle_repeats_and_both_feet_stay_still(self):
        for x, y in zip(
            self.frames[motion.UPRIGHT], self.frames[motion.BORED], strict=True
        ):
            np.testing.assert_array_equal(x, y)
        for name in TARGETS:
            frame = self.frames[name][1]
            np.testing.assert_allclose(frame[0], frame[-1], rtol=0, atol=2e-12)
            for side in ("Left", "Right"):
                foot = frame[:, self.actor.names[side + "Foot"]]
                self.assertLess(np.ptp(foot, axis=0).max(), 1.0e-7)
            head = frame[:, self.actor.names["Head"], :3, 3] * self.px
            self.assertGreater(np.ptp(head, axis=0).max(), 0.08)

    def test_native_markers(self):
        for name, targets in TARGETS.items():
            clip = self.clips[name]
            t, tracks, _ = read_tracks(self.actor, clip)
            keys = game_keys(clip["extras"], t)
            world = self.frames[name][1][keys * self.steps]
            for k, pose in enumerate(motion.ORDER):
                for values in tracks.values():
                    np.testing.assert_array_equal(values[keys[k]], values[keys[pose]])
                np.testing.assert_allclose(world[k], world[pose], rtol=0, atol=2e-12)
            errors = trace_errors(self.actor, world[:4], self.px, np.asarray(targets))
            limit = 3.35 if name == motion.UPRIGHT else 1.15
            self.assertLess(errors.max(), limit, name)

    def test_hands_and_string(self):
        for name in TARGETS:
            world = self.frames[name][1]
            check_bow(self, self.actor, world, self.px, name, False)
            if name == motion.READY:
                for side, y in zip(("Left", "Right"), motion.STATIONS, strict=True):
                    check_contact(self, self.actor, world, self.px, side, y)

    def test_clearance(self):
        for name in TARGETS:
            with self.subTest(name=name):
                check_mesh(self, self.actor, self.frames[name][1], self.px, name)
