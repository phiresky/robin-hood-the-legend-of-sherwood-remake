"""Check the staff caps, planted poses, joints and unrelated tracks."""

import os
import unittest
from pathlib import Path

import numpy as np

import forest_relax as idle
import forest_staff_length as staff
from carryfit import subset
from forest_provoke import TAUNT
from guard_restore_playback import read_tracks
from halberd import prop_scale
from sling_clearance import prop
from stock_playback import world_matrices


class StaffShape(unittest.TestCase):
    def test_only_the_two_end_assemblies_move(self):
        y = np.array([12.285, 12.915, 35.595, 36.225, 36.54])
        v = np.ones((330, 3), dtype="<f4")
        v[:, 1] = np.repeat(np.r_[-y, y], 33) / 34.45
        ref = v.copy()
        result = staff.trim(v, 34.45)
        np.testing.assert_array_equal(v, ref)
        np.testing.assert_array_equal(result[:, [0, 2]], v[:, [0, 2]])
        change = (result[:, 1] - v[:, 1]) * 34.45
        np.testing.assert_allclose(
            change, np.repeat([0, 1.54, 0, -1.54], [66, 99, 66, 99]), atol=1e-5
        )
        with self.assertRaises(ValueError):
            staff.trim(result, 34.45)

    def test_plant_and_return(self):
        path = staff.distance(TAUNT, 114)
        np.testing.assert_array_equal(path[:57], path[112:55:-1])
        self.assertEqual(path[-1], 0)
        np.testing.assert_array_equal(path[:27], 0)
        np.testing.assert_allclose(path[40:73], 1.54)
        draw = staff.distance(idle.DRAW, 105)
        np.testing.assert_array_equal(draw[:81], 0)
        np.testing.assert_allclose(draw[96:], staff.distance(idle.LOOK, 9))
        with self.assertRaises(ValueError):
            staff.distance(idle.DRAW, 104)


@unittest.skipUnless(os.getenv("FOREST_STAFF_LENGTH"), "Set FOREST_STAFF_LENGTH")
class StaffPlayback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.actor, doc = subset(Path(os.environ["FOREST_STAFF_LENGTH"]), ())
        cls.clips = {c["name"]: c for c in doc["animations"]}
        cls.px = prop_scale(cls.actor, "RobinHood")

    def test_stationary_contacts(self):
        for name in staff.PLANTED:
            _, tracks, _ = read_tracks(self.actor, self.clips[name])
            w = world_matrices(self.actor, tracks)
            if name == TAUNT:
                w = w[40:73]
            elif name == idle.DRAW:
                w = w[96:]
            pole = w[:, self.actor.names["Staff"]]
            np.testing.assert_allclose(np.ptp(pole, axis=0), 0, atol=1e-6)
            v, _ = prop(self.actor, w[0], "Staff", self.px)
            self.assertTrue(0 <= v[:, 1].min() < 0.01, name)
            extent = (v - pole[0, :3, 3] * self.px) @ pole[0, :3, 1]
            np.testing.assert_allclose(
                [extent.min(), extent.max()], [-35, 35], atol=1e-5
            )

    @unittest.skipUnless(os.getenv("FOREST_LONG_STAFF"), "Set FOREST_LONG_STAFF")
    def test_only_the_plant_and_palm_change(self):
        actor, doc = subset(Path(os.environ["FOREST_LONG_STAFF"]), ())
        self.assertEqual(list(self.clips), [c["name"] for c in doc["animations"]])
        for attr in ("v", "j", "w", "faces", "inv"):
            np.testing.assert_array_equal(
                getattr(actor, attr), getattr(self.actor, attr)
            )
        for clip in doc["animations"]:
            name = clip["name"]
            new = self.clips[name]
            self.assertEqual(new["extras"], clip["extras"])
            old_time, original, how = read_tracks(actor, clip)
            time, tracks, mode = read_tracks(self.actor, new)
            np.testing.assert_array_equal(old_time, time)
            self.assertEqual(how, mode)
            for key, values in tracks.items():
                if name in staff.PLANTED and key == staff.POSITION:
                    continue
                if (
                    name == TAUNT
                    and key[1] == "rotation"
                    and key[0]
                    in ("RightShoulder", "RightArm", "RightForeArm", "RightHand")
                ):
                    continue
                np.testing.assert_array_equal(
                    values, original[key], err_msg=f"{name} {key}"
                )
            if name not in staff.PLANTED:
                continue
            before = world_matrices(actor, original)
            after = world_matrices(self.actor, tracks)
            shaft = self.actor.names["Staff"]
            motion = (after[:, shaft, :3, 3] - before[:, shaft, :3, 3]) * self.px
            distance = staff.distance(name, len(time))
            np.testing.assert_allclose(
                motion, before[:, shaft, :3, 1] * distance[:, None], atol=1e-5
            )
            if name == TAUNT:
                hand = self.actor.names["RightGrasp"]
                moved = (after[:, hand, :3, 3] - before[:, hand, :3, 3]) * self.px
                np.testing.assert_allclose(moved, motion, atol=2e-5)


if __name__ == "__main__":
    unittest.main()
