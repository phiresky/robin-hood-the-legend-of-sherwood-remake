"""Check that the offline review compares identical frames and props."""

import csv
import tempfile
import unittest
from pathlib import Path

from contact_report import collect


def write(path, fields, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(fields.split())
        writer.writerows(rows)


class ContactReportTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "current"
        self.prior = Path(folder.name) / "previous"
        for root in (self.root, self.prior):
            write(
                root / "temporal.csv",
                "bank action poses previous following frame drift_frame exit_relative_px exit_relative_marker",
                [
                    ["B", "Walk", 1, "", "", "", "", "", ""],
                    ["B", "Rise", 1, "", "Walk", "", "", 11, "Head"],
                ],
            )
            frames = [
                [action, d, 0, 1, 0.8 if d == 0 else 0.6]
                for action in ("Walk", "Rise")
                for d in (0, 1)
            ]
            props = [
                ["B", "Walk", 0, "Sword", 2, 3, 0, 0, "R", "hand"],
                ["B", "Walk", 0, "Shield", 2, 5, 1, 9, "L", "possible_stow"],
                ["B", "Rise", 0, "", 2, "", "", "", "", "hidden"],
            ]
            if root == self.prior:
                frames[0][-1] = 0.5
                frames.reverse()
                props[0][5] = 10
                props[0][-1] = "possible_stow"
                props.reverse()
            write(root / "after/B.csv", "action direction frame ticks iou", frames)
            write(
                root / "weapons.csv",
                "bank action frame weapon directions worst_gap_px direction grip_gap_px hand attachment",
                props,
            )

    def test_exact_direction_and_prop_even_with_shuffled_prior(self):
        clips, rows = collect(self.root, self.prior)
        self.assertEqual(rows["shape"][0], [0, 0, 0, "", 0.8, 0.5])
        self.assertEqual(rows["weapon"][0], [0, 0, 0, "Sword", 3, 10])
        # Do not silently measure a change from a stowed prop to a held one.
        self.assertEqual(rows["hand"], [[0, 0, 1, "Sword · R", 0, None]])
        self.assertEqual(rows["exit"], [[1, 0, 1, "Head", 11, 11]])
        self.assertEqual(clips[1][4], 0)

    def test_missing_direction_is_an_error(self):
        for root in (self.root, self.prior):
            write(
                root / "after/B.csv",
                "action direction frame ticks iou",
                [[action, 0, 0, 1, 0.7] for action in ("Rise", "Walk")],
            )
        with self.assertRaisesRegex(ValueError, "incomplete facing"):
            collect(self.root, self.prior)
