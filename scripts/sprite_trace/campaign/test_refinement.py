"""Regression checks for the campaign mesh review and direction sheets."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from compare_passes import build
from repair_cast import refit
from review_shape import assess


class RefinementTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.prior = self.root / "prior"
        self.run = self.root / "run"
        self.folder = "Cast Archer00.rhs.d"
        self.bank = self.prior / "patch" / self.folder
        self.bank.mkdir(parents=True)
        self.rows = [
            {
                "action": "Walking",
                "direction": 0,
                "action_id": 3,
                "path": "frames",
                "frames": [
                    {"file": "0.png", "offset_x": 20, "offset_y": 0, "delay": 3}
                ],
            }
        ]
        self.manifest = json.dumps(
            {"profiles": [{"center_x": 21, "center_y": 6, "rows": self.rows}]}
        )
        (self.bank / "manifest.json").write_text(self.manifest)

    def test_reference_clips_are_read_only(self):
        names = ["WaitingUpright", "WaitingUprightBored", "Climb"]
        clips = [
            SimpleNamespace(name=name, channels=[], extras={"frames": [{}]})
            for name in names
        ]
        actor = SimpleNamespace(data=b"", a=SimpleNamespace(animations=clips))
        doc = {"animations": [{"name": name} for name in ["Other", *names]]}
        seen = []

        def record(bank, clip, model, tracks, original):
            seen.append((clip.name, model.a.animations[0].name))

        with (
            patch("repair_cast.subset", return_value=(actor, doc)) as subset,
            patch("repair_cast.save"),
        ):
            src = self.root / "Archer00.glb"
            refit(
                src,
                self.root / "out.glb",
                {"Climb"},
                record,
                isolated=True,
                references=("WaitingUpright",),
            )
        subset.assert_called_once_with(src, ("Climb", "WaitingUpright"))
        self.assertEqual(seen, [("Climb", "WaitingUpright")])
        self.assertEqual((self.root / "out.json").read_text(), "{}")

    def test_comparison_resolves_base_and_preserves_anchors(self):
        raw = self.root / "raw"
        raw.mkdir()
        (raw / "manifest.json").write_text(self.manifest)
        frames = self.prior / "base" / self.folder / "frames"
        frames.mkdir(parents=True)
        (frames / "0.png").write_bytes(b"old")
        updated = self.run / "patch" / self.folder
        (updated / "frames").mkdir(parents=True)
        (updated / "manifest.json").write_text(
            self.manifest.replace("0.png", "mesh-4-0.png")
        )
        (updated / "frames" / "mesh-4-0.png").write_bytes(b"new")
        with (
            patch("compare_passes.source", return_value=raw),
            patch("compare_passes.embedded_frames", return_value=[[[-1, -6, "cmVm"]]]),
        ):
            build("Archer00", self.prior, self.run)
        path = self.run / "comparisons" / b"Archer00".hex() / "3.js"
        _, _, views, png = json.loads(
            path.read_text().removeprefix("receiveFrames(").removesuffix(")")
        )
        ticks, points = views["0"][0]
        self.assertEqual(ticks, 4)
        self.assertEqual([p[:2] for p in points], [[-1, -6]] * 3)
        self.assertEqual([png[p[2]] for p in points], ["cmVm", "b2xk", "bmV3"])

    def test_mesh_gate_retains_complete_prior_or_complete_candidate(self):
        shapes = self.root / "shapes"
        shapes.mkdir()
        (self.prior / "models").mkdir()
        (self.prior / "after").mkdir()
        (self.prior / "models" / "Archer00.glb").write_bytes(b"original")
        (shapes / "Archer00.glb").write_bytes(b"candidate")
        metrics = "iou,extent_px,max_extent_px\n"
        (self.prior / "after" / "Archer00.csv").write_text(metrics + "0.5,2,4\n")

        def bake(bank, base, candidate, rendered, actions, prefix):
            rendered.mkdir(parents=True, exist_ok=True)
            (rendered / "manifest.json").write_text("new")

        def measure(bank, rendered, viewer, trial):
            trial.parent.mkdir(exist_ok=True)
            trial.write_text(metrics + score)

        for score, expected in [
            ("0.51,2,4\n", True),
            ("0.51,4,10\n", False),
            ("0.48,1,1\n", False),
        ]:
            with (
                self.subTest(score=score),
                patch("review_shape.bake_edits", bake),
                patch("review_shape.frame_audit.measure", measure),
            ):
                assess("Archer00", self.prior, self.run, shapes)
                self.assertEqual(
                    (self.run / "models" / "Archer00.glb").read_bytes(),
                    b"candidate" if expected else b"original",
                )
                self.assertEqual(
                    (self.run / "patch" / self.folder / "manifest.json").read_text(),
                    "new" if expected else self.manifest,
                )
                self.assertEqual(
                    (self.run / "after" / "Archer00.csv").read_text(),
                    metrics + (score if expected else "0.5,2,4\n"),
                )
