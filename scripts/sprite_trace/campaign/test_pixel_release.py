"""Small archive fixtures cover split sheriff profiles and atomic publication."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        try:
            import pixel_release
        except FileNotFoundError as e:
            self.skipTest(str(e))
        self.release = pixel_release
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_sheriff_paths(self):
        from campaignpack import bank_dir

        upper = self.root / "Cast Sherif.rhs.d"
        lower = self.root / "Cast sherif.rhs.d"
        upper.mkdir()
        self.assertEqual(bank_dir(self.root, "sherif"), upper)
        lower.mkdir()
        self.assertEqual(bank_dir(self.root, "sherif"), lower)
        self.assertEqual(bank_dir(self.root, "Sherif"), upper)

    def test_archive(self):
        part = self.root / "incremental" / "sherif.zip"
        part.parent.mkdir()
        (self.root / "results").mkdir()
        (self.root / "results/sherif.bake.json").touch()
        dest = self.root / "Campaign.zip"
        prefix = "Data/Characters/sherif.rhs.d/"
        row = {"path": "frames", "frames": [{"file": "a.png"}]}
        with ZipFile(part, "w") as archive:
            archive.writestr(
                prefix + "manifest.json", json.dumps({"profiles": [{"rows": [row]}]})
            )
        with patch.multiple(
            self.release,
            BANKS=["sherif"],
            CAMPAIGN_FRAMES=1,
            metadata=lambda: [("mod.json", b"{}")],
        ):
            with self.assertRaisesRegex(ValueError, "missing frame"):
                self.release.build(self.root, dest)
            self.assertFalse(dest.exists())
            with ZipFile(part, "a") as archive:
                archive.writestr(prefix + "frames/a.png", b"sprite")
            self.release.build(self.root, dest)
            with ZipFile(dest) as archive:
                self.assertEqual(archive.read("mod.json"), b"{}")
                self.assertEqual(archive.read(prefix + "frames/a.png"), b"sprite")
            with self.assertRaises(FileExistsError):
                self.release.build(self.root, dest)
