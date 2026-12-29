"""Town hand and gear regressions. ROBIN_TOWN_RESTORED enables GLB tests."""

import os
import unittest
from pathlib import Path

import numpy as np
from carryfit import subset
from guard_restore_hand import LAYOUTS as GUARD_LAYOUTS
from guard_restore_hand import influences
from halberd import prop_scale
from hand_intersections import HandSurfaces
from scipy.spatial.transform import Rotation
from stock_playback import world_matrices
from town_contacts import ACTIONS, PLAIN, contacts
from town_playback import collisions
from town_restore import LAYOUTS
from town_restore_gear import quiver
from town_restore_path import EQUIP, LOAD, STOW, UNLOAD, offset, solve
from trimesh import Trimesh


class TownRestoration(unittest.TestCase):
    def test_short_thumb_does_not_move_other_fingers(self):
        points = np.array(
            [
                [x, -0.115 * i, z]
                for x in (-1.0, 0.1)
                for i in range(43)
                for z in (0.0, 0.1)
            ]
        )
        faces = []
        for start, count in ((0, 43), (86, 25)):
            for k in range(start, start + 2 * count - 2, 2):
                faces.extend([[k, k + 1, k + 2], [k + 1, k + 2, k + 3]])
        faces.extend([[0, 1, 86], [1, 86, 87]])
        for layout in LAYOUTS.values():
            weights = influences(layout, points[:136], np.array(faces))
            np.testing.assert_array_equal(weights[85, 4:], 0)
            np.testing.assert_array_equal(weights[135, 1:4], 0)
            self.assertGreater(weights[135, 5], 0.9)
            np.testing.assert_allclose(weights.sum(1), 1)
        for layout in GUARD_LAYOUTS.values():
            self.assertEqual(layout.thumb_scale, 1.0)
            with self.assertRaisesRegex(ValueError, "distinct thumb"):
                influences(layout, points[:136], np.array(faces))

    def test_routing_preserves_endpoints_and_arm_lengths(self):
        for name, duration in ((EQUIP, 9), (STOW, 7)):
            shift = offset(name, np.linspace(0, duration, 12 * duration + 1))
            np.testing.assert_allclose(shift[[0, -1]], 0, atol=1e-10)
            anchors = np.tile(
                [[0, 0, 0], [4, 2, 1], [9, 0, 2], [9, 2, 10]], (len(shift), 1, 1)
            )
            turns = solve(anchors, shift)
            np.testing.assert_allclose(np.linalg.det(turns), 1, atol=1e-6)

    def test_quiver_has_recess_and_five_fletched_arrows(self):
        v, n, c, f = quiver()
        mesh = Trimesh(v, f, process=False)
        self.assertTrue(mesh.is_watertight)
        np.testing.assert_allclose(np.linalg.norm(n, axis=1), 1, atol=1e-5)
        self.assertTrue(((0 <= c) & (c <= 1)).all())
        shell, *arrows = sorted(mesh.split(), key=lambda m: -m.volume)
        self.assertEqual(len(arrows), 5 * 4)
        self.assertLess(
            shell.vertices[
                np.hypot(shell.vertices[:, 0], shell.vertices[:, 2]) < 0.01, 1
            ].max(),
            0.16,
        )

    @unittest.skipUnless(
        os.getenv("ROBIN_TOWN_RESTORED"), "Requires restored RobinTown.glb"
    )
    def test_gear_and_hand_contacts(self):
        path = Path(os.environ["ROBIN_TOWN_RESTORED"])
        a, doc = subset(path, ())
        np.testing.assert_array_equal(a.j[a.w == 0], 0)
        px = prop_scale(a, "RobinTown")
        hands = HandSurfaces(a)
        for clip in doc["animations"]:
            name = clip["name"]
            with self.subTest(name=name):
                tracks = {
                    (a.nodes[ch["target"]["node"]].name, ch["target"]["path"]): a.get(
                        clip["samplers"][ch["sampler"]]["output"]
                    )
                    for ch in clip["channels"]
                }
                w = world_matrices(a, tracks)
                self.assertEqual(list(hands.intersections(w, px)), [])
                n = len(clip["extras"]["frames"])
                step = max(1, (len(w) - 2) // max(1, n - 1))
                if name in PLAIN | ACTIONS:
                    self.assertIsNone(
                        contacts(
                            name,
                            clip["extras"]["actionDone"],
                            w[np.arange(n) * step],
                            a.names,
                            px,
                        )
                    )
                if name in (LOAD, UNLOAD):
                    q = Rotation.from_quat(tracks["Arrow", "rotation"])
                    self.assertLess(
                        (q[:-1].inv() * q[1:]).magnitude().max(), np.deg2rad(40)
                    )
        self.assertEqual(list(collisions(path, 2)), [])


if __name__ == "__main__":
    unittest.main()
