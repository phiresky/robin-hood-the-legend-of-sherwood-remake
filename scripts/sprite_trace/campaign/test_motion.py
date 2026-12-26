"""Regression cases for stance fitting and independent transition keys."""

import unittest

import numpy as np

from motion_arrow import select as arrows
from motion_cast import select
from motion_feet import support
from motion_seams import correspondence


class MotionTest(unittest.TestCase):
    def test_wrap_contact_uses_distance_entering_first_pose(self):
        points = np.array([[0, 2, 0], [0, 2, -3], [0, 7, 0], [0, 2, 4]], dtype=float)
        change = support(points, [4, 3, 2, 2])
        np.testing.assert_allclose(change, 0, atol=1e-10)

    def test_drift_reduces_without_moving_an_airborne_foot(self):
        points = np.array([[0, 2, 1], [1, 2, -4], [0, 7, 0], [0, 2, 4]], dtype=float)
        change = support(points, [4, 3, 2, 2])
        adjusted = points + change
        np.testing.assert_allclose(change[2], 0, atol=1e-10)
        self.assertLess(np.linalg.norm(adjusted[1] - adjusted[0] + [0, 0, 3]), 0.3)

    def test_matching_images_require_all_offsets_and_facings(self):
        rest = [[[0, 5, str(i)]] for i in range(16)]
        trans = [[[0, 5, str(i)], [0, 5, str(i)]] for i in range(16)]
        self.assertEqual(correspondence(rest, trans), {0: 0, 1: 0})
        trans[15][0][0] = 1
        self.assertEqual(correspondence(rest, trans), {1: 0})
        self.assertFalse(correspondence(rest, trans[:-1]))

    def test_do_not_draw_a_shaft_in_placeholder_or_mounted_actions(self):
        self.assertEqual(arrows("MerryManStaff", {"ExtractingArrowBow"})[0], set())
        self.assertEqual(arrows("Knight01", {"ExtractingArrowSword"})[0], set())

    def test_solving_multiple_attachments(self):
        actions = {
            "TransitionLoadingBow",
            "ExtractingArrowBow",
            "WalkingUpright",
            "WaitingHidden",
        }
        self.assertEqual(select("Archer00", actions)[0], actions - {"WaitingHidden"})


class InheritanceTest(unittest.TestCase):
    def test_patch_preserves_new_names_and_never_replaces_fresh_renders(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from finish_cast import inherit_frames

        with TemporaryDirectory() as root:
            prior, current = Path(root) / "prior", Path(root) / "current"
            prior.mkdir()
            current.mkdir()
            names = ["seam-1.png", "new-pass-7.png", "base.png"]
            for name in names[:2]:
                (prior / name).write_bytes(b"old")
            (current / names[1]).write_bytes(b"new")
            row = {"frames": [{"file": name} for name in names]}
            manifest = {"profiles": [{"rows": [row, row]}]}
            inherit_frames(prior, current, manifest)
            self.assertTrue((current / names[0]).samefile(prior / names[0]))
            self.assertEqual((current / names[1]).read_bytes(), b"new")
            self.assertFalse((current / names[2]).exists())
            row["frames"].append({"file": "../escape.png"})
            with self.assertRaises(ValueError):
                inherit_frames(prior, current, manifest)


class DetailTest(unittest.TestCase):
    def test_combine_archer_motions_and_reference_only_keys(self):
        from motion_detail import select as detail

        names = {"Hitting", "FallingInHole", "ExtractingArrowSword"}
        refs = {"TransitionCharging", "ExtractingArrowBow"}
        selected, _, references = detail("Archer00", names | refs)
        self.assertEqual(selected, names)
        self.assertEqual(set(references), refs)

    def test_town_and_woodland_keep_separate_props(self):
        from motion_detail import select as detail

        bow = {"AimingWithBowUp", "ShootingWithBow", "ExtractingArrowBow"}
        names = bow | {"ExtractingArrowSword"}
        self.assertEqual(detail("RobinTown", names)[0], bow)
        self.assertEqual(detail("RobinHood", names)[0], names)
        self.assertFalse(detail("LittleJohn", names)[0])
