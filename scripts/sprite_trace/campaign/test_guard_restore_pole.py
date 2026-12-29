import unittest

import numpy as np
from guard_restore_pole import ORIENTATION, POSITION, SCALE, plant
from guard_restore_pole_mesh import BUTT, geometry, profile
from scipy.spatial.transform import Rotation


class GuardPole(unittest.TestCase):
    def test_solid_shaft_and_outward_normals(self):
        for bank, lowest in (("Guard A", -33.52), ("Guard B", -27.57)):
            with self.subTest(bank=bank):
                p, n, rgb, f = geometry(bank, 1)
                self.assertTrue(
                    np.all(np.diff([y for y, r, tint in profile(bank)]) > 0)
                )
                self.assertAlmostEqual(p[:, 1].min(), BUTT[bank][0])
                self.assertLess(p[:, 1].min(), lowest - 0.9)
                np.testing.assert_allclose(np.linalg.norm(n, axis=1), 1)
                self.assertTrue(np.all((rgb >= 0) & (rgb <= 1)))
                a, b, c = p[f].transpose(1, 0, 2)
                outward = (np.cross(b - a, c - a) * n[f].mean(axis=1)).sum(axis=1)
                self.assertTrue((outward > 0).all())
                # A hard edge can duplicate its vertices. Weld by position
                # before requiring two opposite winding orders at each edge.
                _, indices = np.unique(p, axis=0, return_inverse=True)
                triangle = indices[f]
                edges = np.stack(
                    (triangle, np.roll(triangle, 1, axis=1)), axis=2
                ).reshape(-1, 2)
                _, counts = np.unique(
                    np.sort(edges, axis=1), axis=0, return_counts=True
                )
                self.assertTrue((counts == 2).all())
                self.assertEqual(len(edges), len(np.unique(edges, axis=0)))

    def test_transition_interpolates_the_rotating_pole(self):
        for bank in BUTT:
            with self.subTest(bank=bank):
                bottom = BUTT[bank][0]
                times = np.array([0, 0.56], dtype="f")
                angles = np.array([[54], [0]])
                px = 32
                original = {
                    POSITION: np.array(
                        [[0.2, 0.83, -0.4], [0.3, (-bottom * 0.91 - 4) / px, 0.23]],
                        dtype="f",
                    ),
                    ORIENTATION: Rotation.from_euler("x", angles, degrees=True)
                    .as_quat()
                    .astype("f"),
                    SCALE: np.full((2, 3), 0.91, dtype="f"),
                    ("RightArm", "rotation"): Rotation.from_euler(
                        "y", [[6], [54]], degrees=True
                    )
                    .as_quat()
                    .astype("f"),
                }
                updated, tracks = plant(
                    bank,
                    "TransitionRunningUprightWaitingUpright",
                    px,
                    original,
                    times,
                    {k: "LINEAR" for k in original},
                )
                self.assertGreater(len(updated), 2)
                self.assertTrue((np.diff(updated) > 0).all())
                np.testing.assert_array_equal(updated[[0, -1]], times)
                self.assertAlmostEqual(
                    tracks[POSITION][-1, 1] * px, -bottom * 0.91, places=4
                )
                fraction = updated / times[-1]
                for key in (ORIENTATION, SCALE, ("RightArm", "rotation")):
                    np.testing.assert_array_equal(tracks[key][[0, -1]], original[key])
                direction = Rotation.from_quat(tracks[ORIENTATION]).as_matrix()[:, :, 1]
                pos = original[POSITION][0] + fraction[:, None] * np.diff(
                    original[POSITION], axis=0
                )
                drift = np.cross((tracks[POSITION] - pos) * px, direction)
                np.testing.assert_allclose(drift, 0, atol=0.00001)

    def test_no_floor_constraint_on_ladder_or_hidden_weapon(self):
        times = np.array([0, 1], dtype="f")
        for action, scale in (("ClimbingLadderUp", 0.9), ("WaitingUpright", 0.0)):
            tracks = {
                POSITION: np.zeros((2, 3)),
                ORIENTATION: np.tile([0.0, 0.0, 0.0, 1.0], (2, 1)),
                SCALE: np.full((2, 3), scale),
            }
            _, new = plant(
                "Guard A", action, 32, tracks, times, {k: "LINEAR" for k in tracks}
            )
            self.assertIs(new, tracks)


if __name__ == "__main__":
    unittest.main()
