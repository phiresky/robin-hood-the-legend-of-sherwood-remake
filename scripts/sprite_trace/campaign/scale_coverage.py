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


def transitions(items, rows, joins):
    """Report a visibility change only when every original facing agrees."""
    cards = {item["name"]: item for item in items}
    counts = {(r["bank"], r["action"]): r["poses"] for r in rows}
    by_bank = defaultdict(list)
    unique = set()
    for j in joins:
        bank = j["bank"]
        if not j["same"]:
            continue
        by_bank[bank].append(j)
        if j["appears"] or j["disappears"]:
            unique.add((cards[bank]["file"], j["start"], j["end"]))

    def pose_link(m, action, frame):
        if "player" not in m:
            return escape(action)
        url = m["player"] + f"&clip={quote(action)}&frame={frame}&direction=4"
        return f'<a href="{escape(url)}">{escape(action)}</a>'

    matches = sum(map(len, by_bank.values()))
    flagged = 0
    links = {}
    for bank, item in cards.items():
        edges = by_bank[bank]
        if not edges:
            links[bank] = (
                '<td title="No identical source transition in this audit">—</td>'
            )
            continue
        lines = []
        for j in edges:
            if not (j["appears"] or j["disappears"]):
                continue
            before, after = j["source"], j["target"]
            a = pose_link(item, before, counts[bank, before] - 1)
            b = pose_link(item, after, 0)
            changes = [
                f"{label} {escape(j[key])}"
                for label, key in (("Hides", "disappears"), ("Shows", "appears"))
                if j[key]
            ]
            lines.append(f"<li>{a} → {b}<br><small>{' · '.join(changes)}</small></li>")
        count = f"{len(lines)} / {len(edges)}"
        flagged += len(lines)
        links[bank] = (
            f'<td><details><summary class="incomplete">{count}</summary><ol>{"".join(lines)}</ol></details></td>'
            if lines
            else f"<td>{count}</td>"
        )
    note = f"""<section><h2>Equipment at fall and recovery transitions</h2>
<p>Of {len(joins):,} transitions, {matches:,} reuse the same original sprite at both ends in every facing.
Equipment visibility changes in {flagged:,} of those, or <strong>{len(unique):,} distinct transitions on {len({x[0] for x in unique})} models</strong> after grouping uniforms.</p>
<p>The equipment column counts changes over identical source pairs. Expand a count to inspect each end of a transition.
A dash means there were no identical pairs to check. The <a href="transitions.csv" download>transition data</a> also includes joint and equipment displacement.</p></section>"""
    return links, note


def page(items, rows, joins=None):
    columns = ""
    if joins is not None:
        links, note = transitions(items, rows, joins)
        columns = "<th>Equipment</th>"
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
ol{{max-width:22em;text-align:left;white-space:normal;padding-left:1.6em}}ol li{{margin:.75em 0}}section{{margin-top:32px}}h2{{margin:0}}section p{{margin-top:4px}}@media(max-width:640px){{body{{font-size:14px}}ul{{columns:1}}}}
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
    if joins is not None:
        parts.append(note)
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
<div class="scroll"><table><thead><tr><th>Sprite set</th><th>Profiles</th><th>Actions</th><th>Poses</th>{columns}<th>GLB file</th></tr></thead><tbody>""")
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
{links[m["name"]] if joins is not None else ""}<td><a download href="{escape(m["file"])}">{escape(m["key"])}</a></td></tr>""")
        parts.append(
            '</tbody></table></div><p><a href="#top">Back to totals ↑</a></p></section>'
        )
    return "\n".join(parts) + "\n</html>\n"


def build(data, root, assets=None):
    items, rows = collect(data, root)
    joins = None
    if assets is not None:
        from fall_joins import collect as audit_joins

        joins = list(audit_joins(root, assets))
        if not joins:
            raise ValueError("No fall or recovery pairs in the gallery")
    with TemporaryDirectory(dir=root) as folder:
        report = Path(folder) / "coverage.html"
        sheet = Path(folder) / "coverage.csv"
        report.write_text(page(items, rows, joins), encoding="utf-8")
        if joins is not None:
            extra = Path(folder) / "transitions.csv"
            with extra.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=joins[0].keys())
                writer.writeheader()
                writer.writerows(joins)
            extra.replace(root / extra.name)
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
    parser.add_argument(
        "--assets",
        type=Path,
        help="Include fall and recovery checks against CastViewer/assets",
    )
    print(build(**vars(parser.parse_args())), "actions with matching metadata")
