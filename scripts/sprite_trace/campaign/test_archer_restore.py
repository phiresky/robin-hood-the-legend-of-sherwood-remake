"""Archer hand tests. Set ARCHER_RESTORED to check an exported shared GLB."""

import os
import unittest
from pathlib import Path

import numpy as np
from archer_contacts import SHOT, SOURCES, contacts
from archer_playback import arrow_collisions
from archer_restore import BEND, LAYOUTS, closure
from carryfit import subset
from halberd import prop_scale
from hand_intersections import HandSurfaces, regions
from scipy.spatial.transform import Rotation
from stock_playback import world_matrices


class ArcherGrip(unittest.TestCase):
    def test_partial_curl_survives_sign_flips_on_both_hands(self):
        amount = np.array([0, 0.17, 0.5, 0.75, 1, 1, 0.6, 0])
        for sign in (-1, 1):
            axis = np.array([0.6, 0.8, 0]) * BEND * sign
            keys = Rotation.from_rotvec(amount[:, None] * axis).as_quat()
            keys[1::2] *= -1
            np.testing.assert_allclose(
                closure(keys.astype("f"), axis), amount, atol=1e-6
            )

    def test_rejects_twist_or_excessive_flexion(self):
        axis = np.array([0, 0, BEND])
        for vector in ([0.3, 0, 0.2], [0, 0, BEND + 0.1], [0, 0, -0.2]):
            with self.assertRaises(ValueError):
                closure(Rotation.from_rotvec([vector]).as_quat(), axis)

    def test_joint_falloffs_stay_ordered_across_fingers_and_thumb(self):
        for layout in LAYOUTS.values():
            depth = np.linspace(0, 8, 1024)[:, None]
            bends = np.clip((depth - layout.centers) / layout.widths + 0.5, 0, 1)
            for i in (0, 1, 3):
                self.assertTrue((bends[:, i] >= bends[:, i + 1]).all())
            self.assertAlmostEqual(layout.pivots[0][2], np.deg2rad(67))

    @unittest.skipUnless(os.getenv("ARCHER_RESTORED"), "Requires restored Archer GLB")
    def test_exported_surfaces_and_constraints(self):
        actor, doc = subset(Path(os.environ["ARCHER_RESTORED"]), ())
        scale = prop_scale(actor, "Archer00")
        hands = HandSurfaces(actor)
        found = set()
        for clip in doc["animations"]:
            name = clip["name"]
            with self.subTest(name=name):
                tracks = {
                    (
                        actor.nodes[ch["target"]["node"]].name,
                        ch["target"]["path"],
                    ): actor.get(clip["samplers"][ch["sampler"]]["output"])
                    for ch in clip["channels"]
                }
                world = world_matrices(actor, tracks)
                self.assertEqual(list(hands.intersections(world, scale)), [])
                if name not in SOURCES:
                    continue
                found.add(name)
                self.assertEqual(list(arrow_collisions(actor, world, scale)), [])
                if name == SHOT:
                    # Check the restored mesh itself, independently of grip markers.
                    use, faces = regions(actor)
                    support = actor.skin(world[0])[use[np.unique(faces[0])]]
                    bow = world[0, actor.names["Bow"]]
                    local = (support - bow[:3, 3]) @ bow[:3, :3]
                    radius = np.hypot(local[:, 0], local[:, 2]).min()
                    self.assertGreaterEqual(radius, 0.0178)
                    self.assertLess(radius, 0.021)
                clock = actor.get(clip["samplers"][0]["input"]).ravel()
                duration = np.array(
                    [frame[0] + 1 for frame in clip["extras"]["frames"]]
                )
                knots = np.r_[0, np.cumsum(duration[:-1])] * 0.04
                indices = np.abs(clock[:, None] - knots).argmin(0)
                np.testing.assert_allclose(clock[indices], knots, atol=1e-6)
                self.assertIsNone(
                    contacts(
                        name,
                        clip["extras"]["actionDone"],
                        world[indices],
                        actor.names,
                        scale,
                    )
                )
        self.assertEqual(found, set(SOURCES))


if __name__ == "__main__":
    unittest.main()
