"""Check both sides of the armed recovery and the mid-air handoff."""

import os
import unittest

import numpy as np
from scipy.spatial.transform import Rotation

import forest_fall as fall
import forest_knockback as hit
import forest_rise_staff as rise
from forest_rise import armed_path
from guard_restore_playback import read_tracks
from leg_posture import orientation
from test_forest_knockback import FALLING
from test_forest_rise import Recovery

# Shaft center and direction triangulated from all 16 views upon landing.
LANDING = np.array(
    [
        [-5.133402, 44.740018, 7.435828, 0.88579, -0.286391, 0.36518],
        [-2.966963, 39.558065, 13.694547, 0.732128, -0.587716, 0.344352],
        [-2.911924, 41.431488, 17.855883, 0.689932, -0.723867, 0.003183],
        [0.627275, 37.106431, 19.503616, 0.618015, -0.616768, -0.487498],
    ]
)


class Controls(unittest.TestCase):
    def test_catch_and_release(self):
        data = rise.controls()[rise.RISE]
        self.assertNotIn("staff", data)
        path = armed_path(data, external_staff=True)
        t = np.linspace(0, rise.END, 1001)
        curl = path(t)[:, -2:]
        np.testing.assert_array_equal(curl[t <= rise.LANDING, 1], 1)
        self.assertLess(float(curl[t == 18, 1].item()), 0.7)
        self.assertEqual(float(curl[-1, 1]), 1.0)
        rise.swing(data)
        self.assertLess(curl[(t >= 3) & (t <= 12), 0].max(), 0.2)
        np.testing.assert_array_equal(curl[t >= rise.LANDING, 0], 1)
        self.assertTrue(((0 <= curl) & (curl <= 1)).all())


@unittest.skipUnless(
    os.getenv("FOREST_RISE_STAFF"), "Set FOREST_RISE_STAFF to the exported GLB"
)
class Playback(Recovery, unittest.TestCase):
    variable = "FOREST_RISE_STAFF"
    previous = "FOREST_BEFORE_RISE_STAFF"
    motion = rise
    actions = tuple(rise.ACTIONS)
    rest = hit.REST

    def test_staff_path(self):
        self.check_lines(rise.RISE, np.array([0]), FALLING[-1:], 1.94)
        self.check_lines(rise.RISE, np.array([16, 18, 22, 25]), LANDING, 0.72)

    def test_palm_contact(self):
        t = self.clock[rise.RISE] * 25
        w = self.poses[rise.RISE]
        names = self.actor.names
        staff = w[:, names["Staff"]]
        shaft = orientation(staff)
        hand = orientation(w[:, names["RightHand"]])
        twist = Rotation.from_matrix((hand.swapaxes(1, 2) @ shaft)[t <= 16])
        self.assertLess(np.degrees((twist[0].inv() * twist).magnitude()).max(), 0.2)
        for side, samples, goal in (
            ("Right", t < 14, 0.0),
            ("Right", (np.abs(t - 16) < 1e-5) | (t >= 25), -0.13),
            ("Left", t >= 16, 17.99),
        ):
            palm = w[:, names[side + "Grasp"], :3, 3]
            d = (palm - staff[:, :3, 3]) * self.px
            gap = d[samples] - goal * shaft[samples, :, 1]
            self.assertLess(np.linalg.norm(gap, axis=1).max(), 0.04, side)

    def test_right_hand_releases(self):
        t = self.clock[rise.RISE] * 25
        w = self.poses[rise.RISE][np.searchsorted(t, np.array([18, 22]) - 1e-5)]
        n = self.actor.names
        expected = np.array([[-6.2, 22.6, 16.2], [-5.1, 29.5, 16.8]])
        glove = (
            w[:, n["RightGrasp"], :3, 3] - w[:, n["SpriteOrigin"], :3, 3]
        ) * self.px
        self.assertLess(np.linalg.norm(glove - expected, axis=1).max(), 1.7)
        staff = w[:, n["Staff"]]
        d = (w[:, n["RightGrasp"], :3, 3] - staff[:, :3, 3]) * self.px
        self.assertGreater(
            np.linalg.norm(np.cross(d, orientation(staff)[:, :, 1]), axis=1).min(), 9.0
        )

    def test_ready_to_fight(self):
        name = rise.RISE
        _, tr, _ = read_tracks(self.actor, self.clips[name])
        _, ready, _ = read_tracks(self.actor, self.clips[fall.GUARD])
        self.assertEqual(tr.keys(), ready.keys())
        for key, values in tr.items():
            ref = ready[key][0]
            if key[1] == "rotation" and values[-1] @ ref < 0:
                ref = -ref
            np.testing.assert_allclose(values[-1], ref, atol=2e-5, err_msg=str(key))


if __name__ == "__main__":
    unittest.main()
