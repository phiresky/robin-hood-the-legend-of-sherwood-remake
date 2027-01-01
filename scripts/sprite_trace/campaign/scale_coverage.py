"""Cross-check a gallery against the game roster, including previews and uniforms."""

import argparse
import csv
from collections import defaultdict
from datetime import UTC, datetime
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote, unquote

from scripts.sprite_trace.coverage import audit

from scale_gallery import GROUPS, cards, index


def collect(data, root):
    items = cards(root)
    paths = {m["name"]: root / unquote(m["file"]) for m in items}
    rows = defaultdict(list)
    for row in audit(data, paths):
        rows[row["bank"]].append(row)
    if paths.keys() != rows.keys():
        raise ValueError("Gallery entries differ from the campaign roster")
    for item in items:
        bank = item["name"]
        actions = rows[bank]
        present = [r for r in actions if r["glb"] != "missing"]
        if any(r["glb"] != "metadata matched" for r in present):
            raise ValueError(f"{bank} has incomplete timing data")
        if {r["action"] for r in present} != set(item["actions"]):
            raise ValueError(f"{bank} clip names differ from the gallery")
        native = sum(r["poses"] for r in present)
        if native != item["native"]:
            raise ValueError(f"{bank} pose count differs from the gallery")
        item["expected"] = len(actions)
        item["poses"] = sum(r["poses"] for r in actions)
        item["gaps"] = [r["action"] for r in actions if r["glb"] == "missing"]
        item["profiles"] = actions[0]["profiles"].split(" | ")
    return items, [r for item in items for r in rows[item["name"]]]


def ratio(items, present, total):
    return f"{sum(x[present] for x in items):,} / {sum(x[total] for x in items):,}"


def page(items, rows):
    files = {item["file"]: item for item in items}
    profiles = {p for item in items for p in item["profiles"]}
    size = sum(item["size"] for item in files.values()) / (1 << 20)
    available = sum(r["entries"] for r in rows if r["glb"] != "missing")
    total = sum(r["entries"] for r in rows)
    unique_clips = sum(item["clips"] for item in files.values())
    stamp = datetime.now(UTC).strftime("%d %b %Y · %H:%M UTC")
    parts = [
        f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Animation inventory · Campaign characters</title>
<style>
*{{box-sizing:border-box}} body{{margin:30px auto;padding:0 4vw 50px;max-width:1180px;font:16px/1.5 system-ui,sans-serif;background:#101513;color:#f0ede4}}
h1{{font:normal clamp(32px,5vw,52px) Georgia,serif;margin:20px 0 0}}
a,summary{{color:#94ddae;text-decoration:none;cursor:pointer}}a:hover,summary:hover{{text-decoration:underline}}
nav{{display:flex;flex-wrap:wrap;gap:15px}}small,p{{color:#b3bdb5}}p{{max-width:78ch}}
table{{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}}
th,td{{padding:8px 10px;text-align:right;white-space:nowrap;border-bottom:1px solid #354039}}
th:first-child,td:first-child{{text-align:left}}th{{background:#1b2823}}.scroll{{overflow-x:auto}}
.incomplete,li{{color:#efc480}}li{{overflow-wrap:anywhere}}ul{{columns:2;padding-left:22px}}
section{{margin-top:32px}}h2{{margin:0}}section p{{margin-top:4px}}@media(max-width:640px){{body{{font-size:14px}}ul{{columns:1}}}}
</style>
<nav id="top"><a href="index.html">Character gallery</a><a href="coverage.csv" download>Action data · CSV</a><small>Snapshot · {stamp}</small></nav>
<h1>Animation inventory</h1>
<p>{len(profiles)} game profiles use {len(items)} sprite sets. The gallery holds {len(files)} GLBs
with {unique_clips:,} named clips ({size:,.1f} MiB). Each uniform counts once in the table, even when it shares a GLB.</p>
<p>The check compares action names, IDs, event frames, delays, travel distances and sound IDs.
It covers {available:,} of {total:,} directional frames. Visual checks for grip, pose, color and shadows are separate.</p>
<div class="scroll"><table><thead><tr><th>Group</th><th>Sprite sets</th><th>GLBs</th><th>Actions</th><th>Poses</th></tr></thead><tbody>"""
    ]
    groups = {name: [m for m in items if m["group"] == name] for name in GROUPS}
    for i, (label, group) in enumerate([*groups.items(), ("Total", items)]):
        if not group:
            continue
        link = (
            f'<a href="#group{i}">{escape(label)}</a>'
            if group is not items
            else "Total"
        )
        parts.append(
            f"<tr><th>{link}</th><td>{len(group)}</td><td>{len({m['file'] for m in group})}</td><td>{ratio(group, 'clips', 'expected')}</td><td>{ratio(group, 'native', 'poses')}</td></tr>"
        )
    parts.append("</tbody></table></div>")
    for m in items:
        if m["gaps"]:
            names = "".join(f"<li>{escape(name)}</li>" for name in m["gaps"])
            parts.append(
                f"<section><details><summary>{escape(m['name'])} · {len(m['gaps'])} missing actions</summary><ul>{names}</ul></details></section>"
            )
    for i, (label, group) in enumerate(groups.items()):
        if not group:
            continue
        parts.append(f"""<section id="group{i}"><h2>{escape(label)}</h2>
<p>Select a name for the sprite comparison. Expand a profile count for its game identifiers.</p>
<div class="scroll"><table><thead><tr><th>Sprite set</th><th>Profiles</th><th>Actions</th><th>Poses</th><th>GLB file</th></tr></thead><tbody>""")
        for m in group:
            name = escape(m["name"])
            link = "index.html?q=" + quote(m["name"])
            attr = ' class="incomplete"' if m["gaps"] else ""
            identifiers = "<br>".join(map(escape, m["profiles"]))
            player = (
                f' · <a href="{escape(m["player"])}">Play</a>' if "player" in m else ""
            )
            parts.append(f"""<tr{attr}><td><a href="{link}">{name}</a>{player}</td>
<td><details><summary>{len(m["profiles"])}</summary><small>{identifiers}</small></details></td>
<td>{m["clips"]} / {m["expected"]}</td><td>{m["native"]} / {m["poses"]}</td>
<td><a download href="{escape(m["file"])}">{escape(m["key"])}</a></td></tr>""")
        parts.append(
            '</tbody></table></div><p><a href="#top">Back to totals ↑</a></p></section>'
        )
    return "\n".join(parts) + "\n</html>\n"


def build(data, root):
    items, rows = collect(data, root)
    with TemporaryDirectory(dir=root) as folder:
        report = Path(folder) / "coverage.html"
        sheet = Path(folder) / "coverage.csv"
        report.write_text(page(items, rows), encoding="utf-8")
        with sheet.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
        sheet.replace(root / sheet.name)
        report.replace(root / report.name)
    index(root)
    return ratio(items, "clips", "expected")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path, help="Unpacked game Data directory")
    parser.add_argument("root", type=Path, help="Two-scale campaign gallery")
    print(build(**vars(parser.parse_args())), "actions with matching metadata")
