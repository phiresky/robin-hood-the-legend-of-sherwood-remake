"""Exercise the shared Archer falls in an ordinary GLB player and at sprite scale."""

import os
import unittest
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

import archer_forward as motion
from archer_restore_wood import DEPTH, TIP
from carryfit import subset
from greatsword_falls import grip_axis
from guard_restore_playback import read_tracks
from halberd import prop_scale
from hand_intersections import HandClearance
from leg_posture import orientation
from mesh_contacts import first_pair
from skin import skin_frames
from sling_clearance import prop
from sprite_clock import game_keys
from test_greatsword_falls import check_other_clips, samples

# Lower tip, grip, upper tip and fletching, triangulated across sixteen
# original views. All coordinates use the frame anchor in native pixels.
TARGETS = {
    "DyingUpright": [
        [
            [-10.9799, 18.2186, -7.0662],
            [-0.7846, 39.5418, -4.8135],
            [13.9979, 52.4285, 8.5696],
            [-8.6313, 46.7597, 5.7124],
        ],
        [
            [-10.9281, 14.0939, -6.0944],
            [-0.7784, 35.5567, -5.9229],
            [13.9008, 49.7477, 6.1946],
            [-8.4579, 43.8329, 4.0182],
        ],
        [
            [-10.8457, 9.4739, -6.2729],
            [-0.852, 30.795, -3.2338],
            [13.75, 43.3408, 10.6615],
            [-8.945, 37.4543, 7.5279],
        ],
        [
            [-10.3955, 7.1159, -3.3978],
            [-1.1121, 28.9573, -4.0834],
            [12.8392, 44.2539, 7.5385],
            [-8.9165, 37.45, 5.2599],
        ],
        [
            [-9.8852, 5.4192, -0.2272],
            [-1.2437, 27.0947, -4.6084],
            [12.4485, 44.42, 4.1125],
            [-9.1531, 36.9729, 2.8768],
        ],
        [
            [-9.5154, 0.5922, 1.167],
            [-1.194, 22.7316, 3.2401],
            [12.3947, 36.9606, 16.5284],
            [-9.4197, 29.6608, 13.5223],
        ],
        [
            [-11.82, -0.5224, -5.1918],
            [1.1371, 12.652, 9.7161],
            [13.9291, 12.0342, 29.7082],
            [-10.2773, 13.84, 20.0276],
        ],
        [
            [-14.0447, 9.3622, -2.7487],
            [1.6642, 11.5753, 14.9157],
            [16.8189, -0.3885, 28.7323],
            [-8.0597, 6.3752, 25.6168],
        ],
    ],
    "DyingSword": [
        [
            [-13.579, 39.7965, 14.7181],
            [1.9673, 22.4776, 10.0206],
            [20.1912, 16.2992, -3.8867],
            [-8.5412, 46.7461, 5.612],
        ],
        [
            [-14.4263, 39.1437, 3.3273],
            [-0.2476, 20.2469, 5.6877],
            [20.5374, 10.8986, -0.9675],
            [-8.4004, 43.684, 4.0527],
        ],
        [
            [-9.2831, 35.9968, 11.1959],
            [2.3234, 15.8125, 6.5503],
            [19.1766, 6.0552, -7.0313],
            [-9.0135, 37.4074, 7.5648],
        ],
        [
            [-9.8887, 36.0967, 10.764],
            [1.6656, 15.7943, 6.5207],
            [16.5245, 4.944, -8.4854],
            [-9.082, 37.4737, 5.2615],
        ],
        [
            [-8.1916, 38.1515, 8.7874],
            [1.1677, 16.3789, 7.3549],
            [17.5831, 3.2327, -3.6637],
            [-9.1505, 36.9078, 2.9182],
        ],
        [
            [-9.7735, 30.4996, 16.449],
            [1.3603, 10.2572, 10.9733],
            [18.7389, 0.87, -2.2009],
            [-9.4718, 29.6232, 13.5821],
        ],
        [
            [-1.4065, 7.8667, 34.298],
            [0.1554, -0.2694, 12.048],
            [11.8628, 2.091, -8.4718],
            [-10.3373, 15.0996, 20.0282],
        ],
        [
            [-12.2426, 3.2675, 28.1621],
            [-1.0787, -1.4363, 7.743],
            [19.557, 0.7504, -3.7933],
            [-8.0433, 6.3691, 25.6182],
        ],
    ],
}


class Controls(unittest.TestCase):
    def test_channels_and_contact(self):
        for name, record in motion.controls().items():
            body, fingers = motion.rows(record, 39)
            self.assertEqual(body.shape, (39, 5 + 3 * len(motion.BONES) + 14))
            if name == motion.ARMED:
                np.testing.assert_array_equal(fingers[:, 0], 1.0)
            with self.assertRaises(ValueError):
                motion.rows({**record, "case": record["case"][:-1]}, 39)
            with self.assertRaises(ValueError):
                motion.rows({**record, "joints": {}}, 39)

    def test_no_sign_jump_or_invalid_flexion(self):
        for channel in ("bow", "case", "fingers", "hips"):
            record = motion.controls()[motion.UPRIGHT]
            if channel in ("bow", "case"):
                q = record[channel][1]
                q[3:] = [-v for v in q[3:]]
            else:
                record[channel][3][0] = np.nan if channel == "hips" else 1.1
            with self.assertRaises(ValueError):
                motion.rows(record, 39)

    def test_straight_string(self):
        q = Rotation.from_rotvec([[0.0, 0.0, 0.0], [0.6, -1.7, 0.1]]).as_quat()
        controls = np.c_[np.array([[3.0, 47.0, -1.0], [-8.0, 36.0, 3.0]]), q]
        tr = {}
        motion.equipment(tr, controls, controls, 32.0)
        half = []
        for name in motion.EQUIPMENT[2:]:
            delta = Rotation.from_quat(tr[name, "rotation"]).apply(
                tr[name, "scale"] * [0.0, 1.78, 0.0]
            )
            half.append(tr[name, "translation"] + delta)
        np.testing.assert_allclose(half[0], half[1], atol=1.0e-10)


def check_bow(test, actor, world, px, name, held, grip=motion.GRIP):
    b = world[:, actor.names["Bow"]]
    pole = orientation(b)[:, :, 1]
    for part, size in (("Bow", motion.BOW), ("Quiver", motion.CASE)):
        actual = np.linalg.norm(world[:, actor.names[part], :3, :3], axis=1)
        np.testing.assert_allclose(
            actual, np.broadcast_to(size, actual.shape), atol=2e-6
        )
    for string, sign in (("Upper string", 1.0), ("Lower string", -1.0)):
        s = world[:, actor.names[string]]
        pin = b[:, :3, 3] + b[:, :3, :3] @ [0.0, sign * TIP, -DEPTH]
        knot = b[:, :3, 3] - DEPTH * b[:, :3, 2]
        for actual, expected in (
            (s[:, :3, 3], pin),
            (s[:, :3, 3] + 1.78 * s[:, :3, 1], knot),
        ):
            gap = np.linalg.norm(actual - expected, axis=1) * px
            test.assertLess(gap.max(), 0.002, (name, string))
    if held:
        point = world[:, actor.names["LeftGrasp"], :3, 3]
        gap = (point - b[:, :3, 3]) * px - grip * pole
        tangent = orientation(world[:, actor.names["LeftHand"]]) @ grip_axis(
            actor, "Left"
        )
        test.assertLess(np.linalg.norm(gap, axis=1).max(), 0.021, name)
        test.assertLess(np.linalg.norm(tangent + pole, axis=1).max(), 0.004, name)


def check_mesh(test, actor, world, px, name, *, carried_support=False):
    gloves = [HandClearance(actor, s, forearm=True) for s in ("Left", "Right")]
    for j, body in enumerate(skin_frames(actor, world, px)):
        w = world[j]
        bottom = body[:, 1].min()
        for glove in gloves:
            test.assertIsNone(glove.first(body, w), (name, j, "hand"))
        case = prop(actor, w, "Quiver", px)
        for part in motion.EQUIPMENT:
            v, f = case if part == "Quiver" else prop(actor, w, part, px)
            axes = orientation(w[actor.names[part]])
            if carried_support and part in ("Bow", "Quiver"):
                bottom = min(bottom, v[:, 1].min())
            else:
                test.assertGreater(v[:, 1].min(), 0.0, (name, j, part, "floor"))
            test.assertIsNone(
                first_pair(v, f, axes, body, actor.faces), (name, j, part)
            )
            if part != "Quiver":
                test.assertIsNone(
                    first_pair(v, f, axes, *case), (name, j, part, "quiver")
                )
        test.assertLess(abs(bottom), 0.002, (name, j, "support"))


def trace_errors(actor, world, px, targets):
    origin = world[:, actor.names[motion.ORIGIN], :3, 3]
    b = world[:, actor.names["Bow"]]
    q = world[:, actor.names["Quiver"]]
    tips = np.array(
        [
            [0.0, -0.656, -DEPTH * (0.656 / TIP) ** 2],
            [0.0, 0.0, 0.0],
            [0.0, 0.656, -DEPTH * (0.656 / TIP) ** 2],
        ]
    )
    positions = (
        tips @ b[:, :3, :3].transpose(0, 2, 1) + b[:, None, :3, 3] - origin[:, None]
    ) * px
    fletching = (q[:, :3, 3] - origin) * px + 14.0 * orientation(q)[:, :, 1]
    points = np.concatenate((positions, fletching[:, None]), axis=1)
    return np.linalg.norm(points - targets, axis=2)


@unittest.skipUnless(
    os.getenv("ARCHER_FORWARD"), "Set ARCHER_FORWARD to the fitted bank"
)
class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.actor, cls.doc = subset(
            Path(os.environ["ARCHER_FORWARD"]), tuple(motion.ACTIONS)
        )
        cls.clips = {c["name"]: c for c in cls.doc["animations"]}
        cls.px = prop_scale(cls.actor, "Archer00")
        cls.steps = int(os.getenv("ARCHER_STEPS", "1"))
        cls.frames = {
            name: samples(cls.actor, cls.clips[name], cls.steps)
            for name in motion.ACTIONS
        }

    @unittest.skipUnless(os.getenv("ARCHER_SOURCE"), "Set ARCHER_SOURCE for comparison")
    def test_unrelated_clips(self):
        check_other_clips(
            self,
            Path(os.environ["ARCHER_SOURCE"]),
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
            self.assertLess(errors[:, :3].mean(), 2.0, name)
            self.assertLess(errors[:, :3].max(), 5.0, name)
            self.assertLess(errors[:, 3].mean(), 3.0, name)

    def test_grip_and_string(self):
        for name in (motion.UPRIGHT, motion.ARMED):
            check_bow(
                self,
                self.actor,
                self.frames[name][1],
                self.px,
                name,
                name == motion.ARMED,
            )

    def test_planted_knees(self):
        for name in (motion.UPRIGHT, motion.ARMED):
            seconds, world = self.frames[name]
            contact = world[(seconds * 25 >= 5.0) & (seconds * 25 <= 15.5)]
            self.assertGreater(len(contact), 10)
            for joint in ("LeftLeg", "RightLeg"):
                points = contact[:, self.actor.names[joint], :3, 3] * self.px
                drift = np.ptp(points[:, [0, 2]], axis=0)
                self.assertLess(np.linalg.norm(drift), 0.25, (name, joint))

    def test_floor_and_clearance(self):
        for name in (motion.UPRIGHT, motion.ARMED):
            with self.subTest(name=name):
                check_mesh(self, self.actor, self.frames[name][1], self.px, name)
