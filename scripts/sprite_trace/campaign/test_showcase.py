"""Small regression checks for archive identity and film timing."""

import base64
import csv
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from assemble import SCENES, assemble
from model_archive import build


class ShowcaseTests(unittest.TestCase):
    def test_sheriff_paths_and_viewer_identity(self):
        with tempfile.TemporaryDirectory() as root:
            work = Path(root)
            models = work / "models"
            models.mkdir()
            audit = work / "campaign.csv"
            output = work / "cast.zip"
            names = ["Sherif", "sherif", *[f"bank{i}" for i in range(81)]]
            with audit.open("w", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(["bank", "glb"])
                for i in range(9161):
                    writer.writerow([names[i % len(names)], "metadata matched"])
            for name in names:
                data = name.encode()
                (models / (name + ".glb")).write_bytes(data)
                folder = work / "assets" / data.hex()
                folder.mkdir(parents=True)
                payload = json.dumps([name, base64.b64encode(data).decode(), {}])[1:-1]
                (folder / "model.js").write_text(f"receive({payload})")
            build(models, audit, output, work)
            with zipfile.ZipFile(output) as archive:
                self.assertEqual(archive.read("models/civilian/Sherif.glb"), b"Sherif")
                self.assertEqual(archive.read("models/sherif.glb"), b"sherif")
                self.assertEqual(len({n.lower() for n in archive.namelist()}), 84)
            (models / "sherif.glb").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "Viewer mismatch"):
                build(models, audit, output, work)

    def test_truncated_scene_stops_mux(self):
        self.assertEqual(sum(frames for _, frames, _ in SCENES), 4860)
        metadata = {
            "codec_name": "h264",
            "width": 1920,
            "height": 1080,
            "r_frame_rate": "25/1",
            "nb_frames": "149",
        }
        with (
            patch("assemble.probe", return_value=metadata),
            self.assertRaisesRegex(ValueError, "open.mp4"),
        ):
            assemble(Path("music.wav"), Path("out.mp4"))
