import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from scipy.spatial.transform import Rotation

from guard_idle import apply_pose
from guard_pickup import relax
from halberd_playback import bottle_hand
from stock_playback import check_bottle


class PickupTests(unittest.TestCase):
    def test_smooth_turn_with_quaternion_sign_change(self):
        angles = np.repeat([0, 165], 5)
        v = Rotation.from_euler("x", angles[:, None], degrees=True).as_quat()
        v[5:] *= -1
        relax(v)
        q = Rotation.from_quat(v)
        self.assertLess(np.degrees((q[4].inv() * q[5]).magnitude()), 90)
        np.testing.assert_allclose(
            q.as_euler("xyz", degrees=True)[[0, -1], 0], [0, 165]
        )

    def test_bottle_must_be_in_the_correct_hand_and_appear_on_event(self):
        a = SimpleNamespace(names={"RightGrasp": 0, "LeftGrasp": 1})
        c = SimpleNamespace(extras={"actionDone": 3})
        w = np.zeros((21, 2, 4, 4))
        w[:, 1, 0, 3] = 1
        tr = {
            ("Ale bottle", "scale"): np.zeros((21, 3)),
            ("Ale bottle", "translation"): np.zeros((21, 3)),
        }
        tr["Ale bottle", "scale"][6:] = 1

        def verify(family):
            check_bottle(
                a, c, np.arange(11), tr, w, 2, 24, bottle_hand(Path(family + ".glb"))
            )

        verify("Guard B")
        with self.assertRaisesRegex(ValueError, "palm"):
            verify("Guard A00")
        tr["Ale bottle", "translation"][:, 0] = 1
        verify("Guard A")
        tr["Ale bottle", "scale"][5] = 1
        with self.assertRaisesRegex(ValueError, "visibility"):
            verify("Guard A")

    def test_idle_only_resets_unused_fingers(self):
        finger = ("LeftCurl1", "rotation")
        prop = ("Roast", "scale")
        pole = ("Pole", "translation")
        tr = {finger: np.ones((2, 4)), prop: np.ones((2, 3)), pole: np.ones((2, 3))}
        apply_pose(tr, {pole: np.zeros((1, 3))}, 1, 0)
        np.testing.assert_array_equal(tr[finger][1], [0, 0, 0, 1])
        np.testing.assert_array_equal(tr[finger][0], 1)
        np.testing.assert_array_equal(tr[prop], 1)
        np.testing.assert_array_equal(tr[pole][1], 0)
