import csv
import json
import os
from collections import defaultdict
from pathlib import Path

base = Path(os.environ.get("CAST_DATA", "../../datadirs/fullgame_gog_hackable/Data"))
config = json.loads((base / "Configuration/profile.cpf.json").read_bytes())
banks = defaultdict(list)
for family in ("characters", "soldiers", "civilians"):
    for name, c in config[family].items():
        banks[c["filename"]].append((family, name))

others = {
    p.name[:-6]
    for p in (base / "Characters").glob("*.rhs.d")
    if not p.name.startswith(("ACCESSORIES_", "RELIC_", "BONUS_"))
} - banks.keys()


def source(name):
    return base / "Characters" / (name + ".rhs.d")


def build():
    catalog = {}
    names = set()
    rows = []
    bad = []
    for name in sorted(banks.keys() | others):
        p = source(name)
        data = json.loads((p / "manifest.json").read_text())
        assert len(data["profiles"]) == 1, name
        pr = data["profiles"][0]
        clips = defaultdict(list)
        for r in pr["rows"]:
            clips[r["action"]].append(r)
        ls = {}
        for key, rr in clips.items():
            lengths = [len(x["frames"]) for x in rr]
            ds = {r["direction"] for r in rr}
            if len(rr) != 16 or len(ds) != 16 or len(set(lengths)) != 1:
                bad.append((name, key, len(rr), max(lengths)))
            sig = [
                [(f["delay"], f["distance"], f["sound_id"]) for f in r["frames"]]
                for r in rr
            ]
            ls[key] = {
                "id": rr[0]["action_id"],
                "directions": len(ds),
                "poses": max(lengths),
                "entries": sum(lengths),
                "ticks": sum(f["delay"] + 1 for f in rr[0]["frames"]),
                "done": rr[0]["action_done"],
                "timingSets": len(set(map(str, sig))),
            }
            rows.append([name, key, *ls[key].values()])
            names.add(key)
        catalog[name] = {"profiles": banks[name], "actions": ls}
    print(
        "native",
        len(catalog),
        len(names),
        len(rows),
        sum(x[4] for x in rows),
        sum(x[5] for x in rows),
        "nonuniform",
        len(bad),
        bad[:6],
    )
    Path("roster.json").write_text(json.dumps(catalog, indent=1))
    with open("coverage.csv", "w") as stream:
        writer = csv.writer(stream)
        writer.writerow(["bank", "action", *next(iter(ls.values())).keys()])
        writer.writerows(rows)


if __name__ == "__main__":
    build()
