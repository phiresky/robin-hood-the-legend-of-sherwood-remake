"""Lightweight campaign gallery checks, independent of the model collection and EGL."""

import csv
import json
import os
import struct
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
from PIL import Image
from scripts.third_person.actors import VARIANTS

from scale_coverage import build as inventory
from scale_coverage import transitions
from scale_gallery import cards, index, pixel_counts, publish
from scale_render import default_name, select_materials, sheet, views_for
from scale_viewer import build as player
from test_skin_atlas import uniform_actor


class CardTests(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        base = Path(work.name)
        self.root = base / "display"
        self.root.mkdir()
        staging = base / "cards"
        staging.mkdir()
        bank = base / "Soldier B.glb"
        bank.write_bytes(b"fixture")
        names = ["Soldier B00", "Soldier B01"]
        action = "WaitingUpright"
        for name in names:
            meta = {
                "name": name,
                "names": names,
                "key": bank.stem,
                "size": 7,
                "kind": "work",
                "views": [[action, 0, 22.5], [action, 0, -135], [action, 0, -22.5]],
                "clips": 2,
                "actions": [action, "</script>"],
            }
            (staging / (name + ".json")).write_text(json.dumps(meta))
            (staging / (name + "-size.json")).write_text("[40,60]")
            Image.new("RGBA", (16 * 40, 4 * 60)).save(staging / (name + "-pixels.png"))
            for image in ("0.webp", "1.webp", "2.webp"):
                (staging / (name + "-" + image)).write_bytes(b"fixture")
        publish(self.root, bank, staging, names)

    def test_visibility_uses_identical_references_and_unique_models(self):
        names = ["Soldier B00", "Soldier B01", "Other"]
        items = [
            {
                "name": name,
                "file": "shared.glb",
                "player": "viewer/index.html?bank=" + name.replace(" ", "%20"),
            }
            for name in names
        ]
        rows = [{"bank": name, "action": "Fall", "poses": 7} for name in names]
        first = {
            "source": "Fall",
            "target": "At rest",
            "start": 41,
            "end": 47,
            "appears": "",
            "disappears": "Sword <B>",
            "same": True,
        }
        joins = [dict(first, bank=name) for name in names[:2]]
        joins.extend(
            [
                dict(first, bank=names[0], start=43, disappears=""),
                dict(first, bank=names[-1], same=False),
            ]
        )
        links, note = transitions(items, rows, joins)
        self.assertIn("1 / 2", links[names[0]])
        self.assertIn("1 / 1", links[names[1]])
        self.assertIn("—", links[names[-1]])
        self.assertIn("bank=Soldier%20B01&amp;clip=Fall&amp;frame=6", links[names[1]])
        self.assertIn("clip=At%20rest&amp;frame=0", links[names[1]])
        self.assertIn("Sword &lt;B&gt;", links[names[0]])
        self.assertIn("1 distinct", note)
        self.assertIn("3 reuse", note)

    def test_inventory_counts_shared_clips_once_and_checks_each_bank(self):
        data = self.root.parent / "data"
        config = data / "Configuration"
        config.mkdir(parents=True)
        bank = self.root / "models" / "Soldier B.glb"
        items = cards(self.root)
        names = [item["name"] for item in items]
        profile = {
            "characters": {},
            "soldiers": {name: {"filename": name} for name in names},
            "civilians": {},
        }
        (config / "profile.cpf.json").write_text(json.dumps(profile))
        actions = items[0]["actions"]
        clips = [
            {
                "name": name,
                "channels": [{}],
                "extras": {"actionId": i, "frames": [[1, 0, 0]], "actionDone": 0},
            }
            for i, name in enumerate(actions)
        ]
        body = json.dumps(
            {"skins": [{}], "nodes": [{"skin": 0}], "animations": clips}
        ).encode()
        body += b" " * (-len(body) % 4)
        header = struct.pack("<4sIII4s", b"glTF", 2, 20 + len(body), len(body), b"JSON")
        bank.write_bytes(header + body)
        rows = [
            {
                "action": name,
                "action_id": i,
                "action_done": 0,
                "direction": d,
                "frames": [{"delay": 1, "distance": 0, "sound_id": 0}],
            }
            for i, name in enumerate([*actions, "<Attack>"])
            for d in range(16)
        ]
        for name in names:
            card = self.root / "cards" / f"{name}.json"
            meta = json.loads(card.read_text())
            meta.update(size=bank.stat().st_size, native=2)
            card.write_text(json.dumps(meta))
            manifest = data / "Characters" / f"{name}.rhs.d" / "manifest.json"
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps({"profiles": [{"rows": rows}]}))
        self.assertEqual(inventory(data, self.root), "4 / 6")
        self.assertIn('href="coverage.html"', (self.root / "index.html").read_text())
        report = (self.root / "coverage.html").read_text()
        self.assertIn("2 named clips", report)
        self.assertEqual(report.count("&lt;Attack&gt;"), 2)
        self.assertIn("64 of 96 directional frames", report)
        with (self.root / "coverage.csv").open(newline="") as stream:
            self.assertEqual(len(list(csv.DictReader(stream))), 6)
        rows[0]["frames"][0]["delay"] += 1
        manifest.write_text(json.dumps({"profiles": [{"rows": rows}]}))
        with self.assertRaisesRegex(ValueError, "metadata mismatch"):
            inventory(data, self.root)
        self.assertEqual((self.root / "coverage.html").read_text(), report)

    def test_animation_viewer_reuses_reference_packets_and_shared_glb(self):
        names = ["Soldier B00", "Soldier B01"]
        home = self.root.parent
        source = home / "source"
        runtime = home / "runtime"
        runtime.mkdir()
        (runtime / "app.js").write_text("runtime")
        (runtime / "three-license.txt").write_text("license")
        portraits = home / "portraits"
        portraits.mkdir()
        (portraits / "index.json").write_text(json.dumps({names[0]: ["a"]}))
        (portraits / "hud.json").write_text(json.dumps({names[1]: ["b"]}))
        (portraits / "a").write_bytes(b"speaker")
        (portraits / "b").write_bytes(b"head")
        viewer = self.root / "viewer"
        model_links = []
        for name in names:
            folder = name.encode().hex()
            (source / folder).mkdir(parents=True)
            model_links.append(viewer / "assets" / folder / "model.js")
            for key in (0, 3):
                (source / folder / f"{key}.js").write_text(
                    f'sprites("{name}",{key},[])'
                )
        clips = {
            "WaitingUpright": {"extras": {"actionId": 3}},
            "</script>": {"extras": {"actionId": 0}},
        }
        with patch("scale_viewer.animations", return_value=clips):
            self.assertEqual(player(self.root, source, runtime, portraits), (2, 1))
            self.assertTrue(model_links[0].samefile(model_links[1]))
            packet = model_links[0].read_text()
            self.assertIn(
                '"Soldier B00": {"Dialogue": ["c3BlYWtlcg=="], "HUD": []}', packet
            )
            self.assertIn(
                '"Soldier B01": {"Dialogue": [], "HUD": ["aGVhZA=="]}', packet
            )
            self.assertEqual(packet.count("Zml4dHVyZQ=="), 1)
            first = model_links[0].stat()
            player(self.root, source, runtime, portraits)
            self.assertEqual(first.st_ino, model_links[0].stat().st_ino)
            self.assertIn("Soldier B01", (viewer / "index.html").read_text())
            self.assertIn(
                "viewer/index.html?bank=Soldier%20B01", cards(self.root)[1]["player"]
            )
            bank = self.root / "models" / "Soldier B.glb"
            bank.write_bytes(b"updated")
            os.utime(bank, ns=(first.st_mtime_ns + 1, first.st_mtime_ns + 1))
            self.assertNotIn("player", cards(self.root)[1])
            player(self.root, source, runtime, portraits)
            self.assertTrue(model_links[0].samefile(model_links[1]))
            self.assertNotEqual(packet, model_links[0].read_text())
            self.assertIn("player", cards(self.root)[1])
            group = names[1].encode().hex()
            cached = viewer / "assets" / group / "0.js"
            self.assertTrue(cached.samefile(source / group / "0.js"))
            cached.unlink()
            (source / group / "0.js").write_text('sprites("Soldier B00",0,[])')
            with self.assertRaisesRegex(ValueError, "Incorrect sprite packet"):
                player(self.root, source, runtime, portraits)

    def test_viewer_links_require_the_packaged_pages(self):
        page = self.root / "index.html"
        index(self.root)
        self.assertNotIn("Carrying Robin", page.read_text())
        self.assertNotIn("Robin animations", page.read_text())
        self.assertNotIn("Little John animations", page.read_text())
        pair = self.root.parent / "carry"
        pair.mkdir()
        (pair / "index.html").write_text("paired inspection")
        index(self.root)
        self.assertIn('href="../carry/index.html"', page.read_text())
        self.assertNotIn("Robin animations", page.read_text())
        robin = self.root.parent / "robin"
        robin.mkdir()
        (robin / "index.html").write_text("Robin animation inspection")
        index(self.root)
        self.assertIn('href="../robin/index.html"', page.read_text())
        self.assertNotIn("Little John animations", page.read_text())
        john = self.root.parent / "john"
        john.mkdir()
        (john / "index.html").write_text("Little John animation inspection")
        index(self.root)
        self.assertIn('href="../john/index.html"', page.read_text())

    def test_one_bank_two_uniforms(self):
        self.assertEqual(index(self.root), (2, 1))
        first, second = cards(self.root)
        self.assertEqual(first["file"], second["file"])
        self.assertNotEqual(first["base"], second["base"])
        html = (self.root / "index.html").read_text()
        self.assertEqual(html.count("</script>"), 1)
        self.assertIn("models/Soldier%20B.glb", html)
        self.assertNotIn("DATA_JSON", html)

    def test_incomplete_variant_list_cannot_replace_index(self):
        index(self.root)
        (self.root / "cards" / "Soldier B01.json").unlink()
        saved = (self.root / "index.html").read_bytes()
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            index(self.root)
        self.assertEqual((self.root / "index.html").read_bytes(), saved)

    def test_stale_model(self):
        (self.root / "models" / "Soldier B.glb").write_bytes(b"longer fixture")
        with self.assertRaisesRegex(ValueError, "size changed"):
            cards(self.root)


class RenderingTests(unittest.TestCase):
    def test_pixel_counts_keep_game_anchors_and_ignore_transparent_color(self):
        image = Image.new("RGBA", (16 * 4, 4 * 3), (170, 90, 25, 0))
        # Pose 0, facing 1 has one overlap and one missing pixel.
        image.putpixel((4, 1), (255, 1, 86, 255))
        image.putpixel((4, 4), (0, 6, 40, 255))
        image.putpixel((5, 1), (255, 255, 255, 255))
        # The second pose has a one-pixel shift at facing 15.
        image.putpixel((62, 8), (255, 10, 30, 255))
        image.putpixel((63, 11), (255, 10, 30, 255))
        x = np.array(pixel_counts(image, (4, 3)))
        self.assertEqual(x.shape, (2, 16, 4))
        np.testing.assert_array_equal(x[0, 1], [1, 1, 0, 306])
        np.testing.assert_array_equal(x[1, 15], [0, 1, 1, 0])
        np.testing.assert_array_equal(x.sum(axis=(0, 1)), [1, 2, 1, 306])
        with self.assertRaises(ValueError):
            pixel_counts(image, (3, 4))
        image.putpixel((10, 6), (0, 0, 0, 74))
        with self.assertRaisesRegex(ValueError, "binary"):
            pixel_counts(image, (4, 3))

    def test_variant_and_fallback_in_both_renderers(self):
        a, p = uniform_actor()
        names = ["Soldier B01", "Soldier B00"]
        source = {
            "material": 0,
            "extensions": {VARIANTS: {"mappings": [{"material": 1, "variants": [0]}]}},
        }
        doc = {
            "extensions": {VARIANTS: {"variants": [{"name": n} for n in names]}},
            "materials": [{}, {}],
            "meshes": [{"primitives": [source]}],
        }
        self.assertEqual(default_name(doc, names), "Soldier B00")
        for slot, color in [(0, (255, 255, 0)), (1, (0, 0, 255)), (0, (255, 255, 0))]:
            select_materials(a, doc, slot)
            idx = a.a.materials[p.material].pbrMetallicRoughness.baseColorTexture.index
            high = a._texture(a.a.textures[idx].source)
            small, _ = a.render_atlas()
            self.assertEqual(high.getpixel((1, 1)), color)
            self.assertEqual(small.getpixel((1, 1)), color)

    def test_sheet_keeps_different_anchors(self):
        mask = np.zeros((4, 4), bool)
        mask[0, 2] = True
        rgb = np.full((4, 4, 3), [32, 72, 151], "u1")
        rows = [[(rgb, mask, -6 + i, -36 + j) for i in range(16)] for j in range(4)]
        image, (w, h) = sheet(rows)
        self.assertEqual(image.size, (w * 16, h * 4))
        for i, j in [(0, 0), (0, 1), (15, 3)]:
            x, y = i * w + 2 + i, j * h + 2 + j
            self.assertEqual(image.getpixel((x, y)), (32, 72, 151, 255))
            self.assertEqual(image.getpixel((x - 1, y))[3], 0)
        with self.assertRaises(ValueError):
            sheet(rows[:2])

    def test_action_and_view_selection(self):
        clip = {"extras": {"frames": [[1]] * 7}}
        choices = views_for(
            dict.fromkeys(["WaitingUpright", "WaitingSword", "AimingWithBow"], clip),
            "Soldier B",
        )
        self.assertEqual(choices[0][:2], choices[1][:2])
        self.assertEqual(choices[2][:2], ["WaitingSword", 2])
        single = views_for({"WaitingUpright": clip}, "Guard A")
        self.assertEqual(single[0][:2], single[2][:2])

    def test_john_shows_the_whistle_cue(self):
        clip = {"extras": {"frames": [[1]] * 10, "actionDone": 5}}
        clips = dict.fromkeys(["WaitingSword", "Whistling", "WaitingUpright"], clip)
        views = views_for(clips, "LittleJohn")
        self.assertEqual(views[0][:2], ["WaitingUpright", 0])
        self.assertEqual(views[2][:2], ["Whistling", 5])
        clip["extras"]["actionDone"] = 10
        with self.assertRaises(ValueError):
            views_for(clips, "LittleJohn")
