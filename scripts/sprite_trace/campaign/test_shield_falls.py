"""Verify the fitted Soldier A bank in the sprite frame and the world frame."""

import os
import unittest
from pathlib import Path

import numpy as np

import shield_falls as falls
from carryfit import subset
from greatsword_falls import grip_axis
from guard_restore_playback import read_tracks
from halberd import prop_scale
from hand_intersections import HandClearance
from leg_posture import orientation
from mesh_contacts import first_pair
from shield_scabbard import LENGTH, SEAT, STUD, TAB
from skin import skin_frames
from sling_clearance import prop
from sprite_clock import game_keys
from test_greatsword_falls import check_other_clips, samples

# Independent fits to the shield crest and rim, leather tip and exposed sword
# in the original views. Each row has front center, up, normal, toe and optional point.
TARGETS = {
    "FallingBackUpright": [
        [
            [13.9315, 26.7729, 9.8587],
            [-0.5611, 0.7724, 0.2976],
            [0.687, 0.2341, 0.6879],
            [12.1394, 5.5577, -1.504],
        ],
        [
            [15.2294, 27.0711, 7.258],
            [-0.5928, 0.7562, 0.2769],
            [0.7767, 0.446, 0.4447],
            [11.9847, 4.5602, 3.6567],
        ],
        [
            [11.1835, 43.9893, 0.9743],
            [-0.1738, -0.3505, -0.9203],
            [0.9631, 0.1347, -0.2331],
            [10.9814, 1.96, 8.9614],
        ],
        [
            [11.1526, 38.2659, 0.1489],
            [-0.2352, -0.1549, -0.9595],
            [0.944, 0.1987, -0.2635],
            [11.003, 0.5889, 13.8019],
        ],
        [
            [11.9001, 22.9358, -2.5094],
            [-0.3631, 0.0142, -0.9317],
            [0.9068, 0.2352, -0.3498],
            [11.9831, 0.8476, 21.3484],
        ],
        [
            [13.2087, 14.529, -5.0976],
            [-0.4819, 0.164, -0.8607],
            [0.87, 0.2058, -0.4479],
            [11.5937, 6.0454, 21.4994],
        ],
        [
            [13.6358, 10.7508, -1.9666],
            [-0.4413, 0.4099, -0.7983],
            [0.8955, 0.2593, -0.3618],
            [12.2069, 0.6239, 21.5145],
        ],
    ],
    "FallingBackSword": [
        [
            [5.8397, 24.562, 13.2115],
            [-0.3766, 0.924, 0.066],
            [0.5435, 0.1626, 0.8235],
            [14.7613, 8.0965, -7.9906],
            [-16.4697, 55.8156, 22.9057],
        ],
        [
            [15.2205, 27.2163, 7.2503],
            [-0.5914, 0.7588, 0.2728],
            [0.7779, 0.4478, 0.4409],
            [14.4827, 6.2001, -2.4348],
            [-4.4646, 62.7629, 9.2767],
        ],
        [
            [11.2014, 44.17, 0.9798],
            [-0.1729, -0.3526, -0.9197],
            [0.963, 0.1354, -0.2329],
            [14.4779, 2.8062, 1.3626],
            [6.0077, 57.0023, -1.9314],
        ],
        [
            [11.1629, 38.437, 0.1527],
            [-0.2362, -0.1537, -0.9595],
            [0.946, 0.1894, -0.2632],
            [14.3936, -0.7813, 6.9776],
            [6.4957, 51.0435, -10.1343],
        ],
        [
            [11.8863, 23.0674, -2.5188],
            [-0.3645, 0.0163, -0.9311],
            [0.9034, 0.2488, -0.3493],
            [10.6484, -1.0255, 21.3183],
            [7.0311, 34.5931, -20.903],
        ],
        [
            [13.2254, 14.6792, -5.0759],
            [-0.4831, 0.1586, -0.8611],
            [0.87, 0.198, -0.4516],
            [11.9402, 3.3956, 21.3052],
            [12.2485, 22.4266, -24.6432],
        ],
        [
            [13.7381, 10.9126, -1.9513],
            [-0.4421, 0.4108, -0.7974],
            [0.8956, 0.2519, -0.3668],
            [13.5273, 0.247, 19.2885],
            [11.7048, 17.0521, -25.5467],
        ],
    ],
    "BeingDeadFallenBack": [
        [
            [9.8882, 9.0774, -2.0841],
            [-0.4172, 0.1385, -0.8982],
            [0.6732, 0.711, -0.2031],
            [12.8917, -1.2577, 20.2707],
        ]
    ],
    "BeingDeadFallenBackSword": [
        [
            [9.8723, 9.226, -2.086],
            [-0.4199, 0.1367, -0.8972],
            [0.6645, 0.7196, -0.2014],
            [13.3596, 0.1845, 19.484],
            [8.6411, 11.1817, -27.6727],
        ]
    ],
}


class Controls(unittest.TestCase):
    def test_control_shapes(self):
        for name, record in falls.controls().items():
            count = 31 if name in (falls.BACK, falls.DRAWN) else 1
            drawn = name.endswith("Sword")
            falls.rows(record, count, drawn)
            for key in record:
                with self.assertRaises(ValueError):
                    falls.rows(
                        {k: v for k, v in record.items() if k != key}, count, drawn
                    )
            with self.assertRaises(ValueError):
                falls.rows(record, count, not drawn)

    def test_broken_quaternion_arcs(self):
        for key in ("shield", "sword", "case"):
            data = falls.controls()[falls.DRAWN]
            for bad in ([0] * 4, [float("nan")] * 4, [-x for x in data[key][0][3:]]):
                data[key][1][3:] = bad
                with self.assertRaises(ValueError):
                    falls.rows(data, 31, True)


def check_handles(test, a, world, px, name, drawn, *, released=False):
    shield = world[:, a.names["Shield"]]
    sword = world[:, a.names["Sword"]]
    case = world[:, a.names["Scabbard"]]
    for part in (shield, sword, case):
        np.testing.assert_allclose(
            np.linalg.norm(part[:, :3, :3], axis=1), 1.0, atol=2e-6
        )
    tab = world[:, a.names[TAB]]
    np.testing.assert_allclose(
        (tab[:, :3, 3] - case[:, :3, 3]) * px, orientation(case) @ STUD, atol=0.01
    )
    for side, item, offset in (
        ("Left", shield, falls.GRIP),
        ("Right", sword, np.zeros(3)),
    ):
        if side == "Right" and released:
            continue
        if not drawn and side == "Right":
            np.testing.assert_allclose(
                orientation(sword), orientation(case) * [-1.0, -1.0, 1.0], atol=1e-5
            )
            np.testing.assert_allclose(
                (sword[:, :3, 3] - case[:, :3, 3]) * px,
                SEAT * orientation(case)[:, :, 1],
                atol=0.01,
            )
            continue
        frame = orientation(item)
        palm = world[:, a.names[side + "Grasp"], :3, 3]
        gap = (palm - item[:, :3, 3]) * px - frame @ offset
        shaft = orientation(world[:, a.names[side + "Hand"]]) @ grip_axis(a, side)
        test.assertLess(np.linalg.norm(gap, axis=1).max(), 0.021, (name, side))
        test.assertLess(
            np.linalg.norm(shaft - frame[:, :, 1], axis=1).max(), 0.004, (name, side)
        )


def check_traced(test, a, clip, px, rows, point_limit=0.3, *, released=False):
    """Compare the shield plane, leather tip and optional blade against the 16-view fits."""
    name = clip["name"]
    t, transforms = samples(a, clip, 1)
    keys = game_keys(clip["extras"], t)[:-1]
    world = transforms[keys]
    target = np.asarray(rows).reshape(len(keys), -1)
    test.assertEqual(
        target.shape[1], 15 if name.endswith("Sword") and not released else 12
    )

    def position(bone):
        return (
            world[:, a.names[bone], :3, 3] - world[:, a.names["SpriteOrigin"], :3, 3]
        ) * px

    def axis(bone):
        return orientation(world[:, a.names[bone]])[:, :, 1]

    def within(p, x, limit):
        test.assertLess(float(np.linalg.norm(p - x, axis=1).max()), limit, name)

    normal = orientation(world[:, a.names["Shield"]])[:, :, 2]
    within(position("Shield") + 2.25 * normal, target[:, :3], 0.8)
    within(axis("Shield"), target[:, 3:6], 0.11)
    within(normal, target[:, 6:9], 0.14)
    # Some toes triangulate below the floor as the weight transfers to the hips.
    within(position("Scabbard") - LENGTH * axis("Scabbard"), target[:, 9:12], 2.05)
    if target.shape[1] == 15:
        within(position("Sword") + 26.68 * axis("Sword"), target[:, 12:15], point_limit)


def check_mesh(test, a, world, px, name, drawn):
    gloves = [HandClearance(a, side, forearm=True) for side in ("Left", "Right")]
    shield = a.names["Shield"]
    primitive = a.a.meshes[a.nodes[shield].mesh].primitives[1]
    strap = a.get(primitive.attributes.POSITION)
    strap_faces = a.get(primitive.indices).reshape(-1, 3)
    for j, body in enumerate(skin_frames(a, world, px)):
        w = world[j]
        test.assertLess(abs(body[:, 1].min()), 0.002, (name, j, "floor"))
        for glove in gloves:
            test.assertIsNone(glove.first(body, w), (name, j, "gauntlet"))
        mat = w[shield, :3]
        handle = (strap @ mat[:, :3].T + mat[:, 3]) * px
        parts = {"grip": (handle, strap_faces)}
        for part in ("Shield", "Sword", "Scabbard", TAB):
            parts[part] = prop(a, w, part, px)
        for part, (v, f) in parts.items():
            axes = orientation(w[shield if part == "grip" else a.names[part]])
            test.assertGreater(v[:, 1].min(), 0.0, (name, j, part, "floor"))
            pair = first_pair(v, f, axes, body, a.faces)
            if part == TAB:
                test.assertIsNotNone(pair, (name, j, "detached tab"))
                test.assertIsNotNone(
                    first_pair(v, f, axes, *parts["Scabbard"]),
                    (name, j, "detached case"),
                )
            else:
                test.assertIsNone(pair, (name, j, part, "body"))
        for left, right in [
            ("Shield", "Sword"),
            ("Shield", "Scabbard"),
            ("grip", "Sword"),
            ("grip", "Scabbard"),
        ] + ([("Sword", "Scabbard")] if drawn else []):
            test.assertIsNone(
                first_pair(*parts[left], np.eye(3), *parts[right]),
                (name, j, left, right),
            )


@unittest.skipUnless(
    os.getenv("SHIELD_FALLS"), "Set SHIELD_FALLS to the equipped Soldier A bank"
)
class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.actor, cls.doc = subset(
            Path(os.environ["SHIELD_FALLS"]), tuple(falls.ACTIONS)
        )
        cls.clips = {c["name"]: c for c in cls.doc["animations"]}
        cls.px = prop_scale(cls.actor, "Soldier A00")
        cls.samples = {
            name: samples(
                cls.actor, cls.clips[name], int(os.getenv("SHIELD_STEPS", "1"))
            )
            for name in falls.ACTIONS
        }

    @unittest.skipUnless(os.getenv("SHIELD_GRIPS"), "Set SHIELD_GRIPS for comparison")
    def test_unrelated_clips(self):
        check_other_clips(
            self, Path(os.environ["SHIELD_GRIPS"]), self.actor, self.doc, falls.ACTIONS
        )

    def test_unconscious_holds(self):
        for fall, rest, flat in [
            (falls.BACK, falls.FAINT, falls.FLAT),
            (falls.DRAWN, falls.ARMED, falls.BLADE),
        ]:
            _, before, _ = read_tracks(self.actor, self.clips[fall])
            _, after, _ = read_tracks(self.actor, self.clips[rest])
            self.assertEqual(before.keys(), after.keys())
            for key, value in after.items():
                np.testing.assert_array_equal(value, before[key][-2:], err_msg=str(key))
            self.assertFalse(
                np.allclose(self.samples[rest][1][0], self.samples[flat][1][0])
            )

    def test_traced_points(self):
        for name, rows in TARGETS.items():
            check_traced(self, self.actor, self.clips[name], self.px, rows)

    def test_support_foot(self):
        for name in (falls.BACK, falls.DRAWN):
            time, world = self.samples[name]
            held = world[time * 25 < 8.001, self.actor.names["RightFoot"], :3, 3][
                :, [0, 2]
            ]
            self.assertLess(float(np.ptp(held, axis=0).max() * self.px), 0.12, name)

    def test_contacts(self):
        for name, (_, world) in self.samples.items():
            with self.subTest(name=name):
                check_handles(
                    self, self.actor, world, self.px, name, name.endswith("Sword")
                )

    def test_mesh(self):
        for name, (_, world) in self.samples.items():
            with self.subTest(name=name):
                check_mesh(
                    self, self.actor, world, self.px, name, name.endswith("Sword")
                )


if __name__ == "__main__":
    unittest.main()
