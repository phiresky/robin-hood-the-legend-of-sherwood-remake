"""Verify the recovery and both ways of standing with the shield."""

import os
import unittest
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

import shield_falls as falls
import shield_rise as rise
from carryfit import subset
from guard_restore_playback import read_tracks
from halberd import prop_scale
from sprite_clock import game_keys
from test_greatsword_falls import check_other_clips, samples
from test_shield_falls import check_handles, check_mesh, check_traced

# Independent 16-view fits. The last two poses in each idle repeat on the way back.
TARGETS = {
    "StandingUp": [
        [
            [13.6361, 10.7495, -1.9663],
            [-0.4412, 0.4098, -0.7984],
            [0.8955, 0.2592, -0.3618],
            [12.0283, 0.1791, 21.3262],
        ],
        [
            [9.4197, 15.1646, 1.4754],
            [-0.4964, 0.3975, -0.7718],
            [0.7219, 0.6828, -0.1126],
            [12.5634, -0.9627, 21.6338],
        ],
        [
            [10.414, 18.6658, 7.7647],
            [-0.4688, 0.6502, -0.5979],
            [0.8584, 0.4951, -0.1347],
            [12.5114, -0.7634, 21.9572],
        ],
        [
            [13.2539, 16.4542, 9.3692],
            [-0.528, 0.5745, -0.6255],
            [0.7791, 0.6207, -0.0876],
            [15.8121, -1.6116, 19.4358],
        ],
        [
            [11.2496, 19.6615, 20.6252],
            [-0.5611, 0.7916, -0.242],
            [0.7435, 0.6105, 0.273],
            [13.3641, -1.8629, 22.6548],
        ],
        [
            [10.7541, 27.4198, 18.3985],
            [-0.551, 0.8189, -0.1606],
            [0.7, 0.5583, 0.4452],
            [12.2051, 2.4702, 16.7558],
        ],
        [
            [10.997, 30.8896, 12.7152],
            [-0.5156, 0.8547, -0.0603],
            [0.6527, 0.4374, 0.6186],
            [11.5215, 5.3882, 7.8337],
        ],
        [
            [8.3236, 32.5662, 6.4366],
            [-0.3206, 0.9469, 0.0244],
            [0.6115, 0.1873, 0.7688],
            [10.7053, 8.0836, -1.4696],
        ],
    ],
    "StandingUpSword": [
        [
            [13.7382, 10.9123, -1.9511],
            [-0.4421, 0.4108, -0.7974],
            [0.8955, 0.2519, -0.3668],
            [13.3356, 0.1021, 19.453],
            [11.7048, 17.0521, -25.5467],
        ],
        [
            [11.0174, 15.2877, 0.9836],
            [-0.3958, 0.4429, -0.8045],
            [0.8736, 0.4518, -0.181],
            [12.9093, -0.9033, 19.8811],
            [0.8911, 24.1294, 5.7578],
        ],
        [
            [10.4058, 18.8008, 7.7523],
            [-0.4657, 0.6525, -0.5978],
            [0.8618, 0.4877, -0.1391],
            [13.2071, -1.0354, 19.4251],
            [-10.7888, -0.5393, 19.8956],
        ],
        [
            [13.2547, 16.5415, 9.3584],
            [-0.5231, 0.584, -0.6207],
            [0.7904, 0.6048, -0.097],
            [12.9088, -0.9886, 22.704],
            [-9.6401, -0.6973, 19.9334],
        ],
        [
            [11.2173, 19.8347, 20.6132],
            [-0.5615, 0.7929, -0.2367],
            [0.7431, 0.6091, 0.2771],
            [12.717, -2.1119, 14.2256],
            [-16.7726, -1.0993, 27.3658],
        ],
        [
            [10.8816, 24.9374, 19.2446],
            [-0.4561, 0.8657, -0.2064],
            [0.7931, 0.5006, 0.347],
            [14.2775, -0.0805, 4.1159],
            [-16.3873, 15.0789, 34.3282],
        ],
        [
            [9.5286, 31.347, 17.3299],
            [-0.3118, 0.9243, -0.2199],
            [0.8286, 0.3778, 0.4132],
            [10.7571, 7.0663, -7.3566],
            [-12.3491, 36.1115, 37.2812],
        ],
        [
            [7.6898, 30.36, 15.5973],
            [-0.1697, 0.953, -0.2511],
            [0.8541, 0.2694, 0.445],
            [3.7016, 7.9059, -16.0647],
            [-5.8542, 48.4626, 33.8762],
        ],
    ],
    "WaitingUpright": [
        [
            [8.3204, 32.5652, 6.4357],
            [-0.321, 0.9468, 0.0242],
            [0.6116, 0.1877, 0.7686],
            [10.6995, 8.0808, -1.4649],
        ],
        [
            [8.3218, 32.5056, 6.4362],
            [-0.3193, 0.947, 0.0351],
            [0.615, 0.1789, 0.768],
            [10.8088, 8.1521, -1.6147],
        ],
        [
            [8.3336, 32.4982, 6.4656],
            [-0.3168, 0.947, 0.0535],
            [0.6168, 0.1628, 0.7701],
            [10.8083, 8.1056, -1.6007],
        ],
        [
            [8.3434, 32.4487, 6.462],
            [-0.324, 0.9429, 0.0778],
            [0.6168, 0.1482, 0.773],
            [10.734, 8.097, -1.5384],
        ],
    ],
    "WaitingSword": [
        [
            [7.6899, 30.3594, 15.5969],
            [-0.1697, 0.953, -0.2511],
            [0.8541, 0.2693, 0.445],
            [3.7026, 7.9026, -16.0726],
            [-5.8475, 48.4538, 33.8822],
        ],
        [
            [7.7685, 30.667, 15.4868],
            [-0.1699, 0.9528, -0.2517],
            [0.8586, 0.2685, 0.4368],
            [3.688, 7.9065, -16.0585],
            [-6.018, 48.502, 33.827],
        ],
        [
            [7.8316, 31.0517, 15.322],
            [-0.1649, 0.9541, -0.2499],
            [0.8562, 0.2642, 0.444],
            [3.6895, 7.9174, -16.0526],
            [-6.1474, 48.7585, 33.7833],
        ],
        [
            [7.856, 31.2498, 15.2532],
            [-0.1668, 0.9558, -0.2421],
            [0.8539, 0.2628, 0.4492],
            [3.6626, 7.9271, -16.0731],
            [-6.2215, 48.9618, 33.8487],
        ],
    ],
}

SEQUENCES = (
    (falls.BACK, falls.FAINT, rise.RISE, rise.IDLE, False),
    (falls.DRAWN, falls.ARMED, rise.ARMED, rise.GUARD, True),
)


class Controls(unittest.TestCase):
    def test_idle_uses_each_original_pose_and_returns_to_rest(self):
        for back, _, up, wait, drawn in SEQUENCES:
            previous = falls.rows(falls.controls()[back], 31, drawn)[-1]
            data = rise.controls()
            motion = rise.extend(previous, data[up], len(rise.KNOTS) - 1, drawn)
            loop = rise.extend(motion[-1], data[wait], 3, drawn)
            np.testing.assert_array_equal(loop[:, :2], 0.0)
            ticks, values = rise.breathe(wait, loop)
            native = np.cumsum([0] + [f[0] + 1 for f in rise.ACTIONS[wait][1]])
            np.testing.assert_allclose(
                values[np.searchsorted(ticks, native)],
                loop[[0, 1, 2, 3, 2, 1, 0]],
                atol=1.0e-10,
            )

    def test_reject_reversed_start(self):
        last = falls.rows(falls.controls()[falls.DRAWN], 31, True)[-1]
        for j in [4, 11, 18]:
            bad = last.copy()
            first = len(last) - j
            bad[first : first + 4] = -last[first : first + 4]
            with self.assertRaisesRegex(ValueError, "rotation arc"):
                rise.extend(bad, rise.controls()[rise.ARMED], len(rise.KNOTS) - 1, True)


@unittest.skipUnless(
    os.getenv("SHIELD_RISE"), "Set SHIELD_RISE to the recovered Soldier A bank"
)
class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.actor, cls.doc = subset(
            Path(os.environ["SHIELD_RISE"]), tuple(rise.ACTIONS)
        )
        cls.clips = {c["name"]: c for c in cls.doc["animations"]}
        cls.px = prop_scale(cls.actor, "Soldier A00")
        cls.samples = {
            name: samples(
                cls.actor, cls.clips[name], int(os.getenv("SHIELD_STEPS", "1"))
            )
            for name in rise.ACTIONS
        }

    @unittest.skipUnless(os.getenv("SHIELD_FALLS"), "Set SHIELD_FALLS for comparison")
    def test_other_actions(self):
        check_other_clips(
            self, Path(os.environ["SHIELD_FALLS"]), self.actor, self.doc, rise.ACTIONS
        )

    def test_joins(self):
        for _, hold, up, wait, _ in SEQUENCES:
            _, rest, _ = read_tracks(self.actor, self.clips[hold])
            _, recovery, _ = read_tracks(self.actor, self.clips[up])
            t, idle, _ = read_tracks(self.actor, self.clips[wait])
            native = game_keys(self.clips[wait]["extras"], t)
            self.assertEqual(rest.keys(), recovery.keys())
            self.assertEqual(rest.keys(), idle.keys())
            for key, channel in recovery.items():
                msg = f"{up} {key}"
                np.testing.assert_array_equal(channel[0], rest[key][-1], err_msg=msg)
                np.testing.assert_array_equal(channel[-1], idle[key][0], err_msg=msg)
                np.testing.assert_array_equal(idle[key][0], idle[key][-1], err_msg=msg)
                np.testing.assert_allclose(
                    idle[key][native[[1, 2]]],
                    idle[key][native[[5, 4]]],
                    atol=1e-6,
                    err_msg=msg,
                )

    def test_traced_points(self):
        for name, rows in TARGETS.items():
            if name in (rise.IDLE, rise.GUARD):
                rows = rows + [rows[2], rows[1]]
            check_traced(
                self, self.actor, self.clips[name], self.px, rows, point_limit=0.45
            )

    def test_support(self):
        for name, (time, w) in self.samples.items():
            if name in (rise.IDLE, rise.GUARD):
                contacts = [(s + "Foot", 0, 41, 0.012) for s in ("Left", "Right")]
            else:
                contacts = [("RightGrasp", 4, 8, 0.24)]
                if name == rise.RISE:
                    contacts.extend(
                        [
                            ("LeftFoot", 8, 12, 0.12),
                            ("RightFoot", 13, 17, 0.12),
                            ("LeftFoot", 17, 23, 0.12),
                        ]
                    )
                else:
                    contacts.extend(
                        [("LeftFoot", 8, 16, 0.21), ("RightFoot", 13, 23, 0.12)]
                    )
            for bone, begin, end, limit in contacts:
                active = (time * 25 >= begin - 1e-4) & (time * 25 <= end + 1e-4)
                p = w[active, self.actor.names[bone], :3, 3] * self.px
                self.assertLess(
                    float(np.ptp(p[:, [0, 2]], axis=0).max()),
                    limit,
                    (name, bone, begin),
                )

    def test_rotation_speed(self):
        for name in rise.ACTIONS:
            times, tr, _ = read_tracks(self.actor, self.clips[name])
            for (bone, kind), v in tr.items():
                if kind != "rotation":
                    continue
                q = Rotation.from_quat(v)
                rate = np.rad2deg((q[:-1].inv() * q[1:]).magnitude()) / np.diff(times)
                # The opening drawing lasts one tick. Only the deployed sword turns
                # nearly a right angle during that tick.
                if name in (rise.IDLE, rise.GUARD):
                    limit = 42.0
                elif bone == "Sword":
                    limit = 2800.0
                else:
                    limit = 2500.0
                self.assertLess(rate.max(), limit, (name, bone))
                self.assertLess(rate[times[:-1] >= 0.16].max(), 970.0, (name, bone))

    def test_grips(self):
        for name, (_, w) in self.samples.items():
            with self.subTest(name=name):
                check_handles(
                    self, self.actor, w, self.px, name, name.endswith("Sword")
                )

    def test_mesh(self):
        for name, (_, w) in self.samples.items():
            with self.subTest(name=name):
                check_mesh(self, self.actor, w, self.px, name, name.endswith("Sword"))


if __name__ == "__main__":
    unittest.main()
