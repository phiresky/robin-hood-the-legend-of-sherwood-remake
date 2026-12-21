"""Build the CastPatrol forest showcase from the tracked KingsReturn mission.

Run with Python 3 to generate a mission-only ZIP for the full game. To include
replacement sprites, pass --banks DIR containing one <bank name>.zip per bank.
Launch the overlay with --mission CastPatrol. The six allied soldiers patrol
automatically. Send the four heroes walking to (430, 660) to follow them.
The ambush script and its original convoy remain active.
"""

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "mods/intro_duel"
# Bank names and profile numbers are in the full game's character and soldier orders.
HEROES = [
    ("RobinHood", 0, 810, 506),
    ("LittleJohn", 2, 828, 540),
    ("LadyMarian", 6, 861, 489),
    ("WillScarlet", 5, 876, 520),
]
SOLDIERS = {"Guard A03": 3, "Soldier A03": 9, "Archer03": 15}


def place_actors(mission):
    spawn = mission["beam_mes"][0]
    mission["beam_mes"] = [
        dict(
            spawn,
            position={"x": x, "y": y},
            direction=11,
            action=3,
            index=i,
            profile_override=profile,
            robin_role=i == 0,
        )
        for i, (_, profile, x, y) in enumerate(HEROES)
    ]

    # Append to preserve the convoy indices referenced by the mission script.
    template = mission["soldiers"][10]
    formation = (
        "Guard A03",
        "Soldier A03",
        "Archer03",
        "Soldier A03",
        "Guard A03",
        "Archer03",
    )
    for i, bank in enumerate(formation):
        row, lane = divmod(i, 2)
        x = 648 + 41 * row + 16 * lane
        y = 557 - 17 * row + 34 * lane
        mission["soldiers"].append(
            dict(
                template,
                position_x=x,
                position_y=y,
                direction=11,
                profile_number=SOLDIERS[bank],
                path_id=len(mission["hiking_paths"]),
                allegiance=0,
                revealed=True,
            )
        )
        turn = (430, 635 + 35 * lane)
        mission["hiking_paths"].append(
            {
                "waypoints": [
                    {"x": u, "y": v, "sector": 0, "level": 0, "command": "None"}
                    for u, v in [turn, (186, 834 + 35 * lane), turn, (x, y)]
                ]
            }
        )


def encode(data):
    return (json.dumps(data, indent=2) + "\n").encode()


def mission_files():
    details = json.loads((SOURCE / "details.json").read_bytes())
    details.update(
        slug="cast_patrol",
        title="Forest Patrol",
        description="Campaign cast on the forest road",
        hackable_missions=["CastPatrol"],
        map="Croisement01",
    )
    yield "details.json", encode(details)

    level = json.loads((SOURCE / "Data/Levels/KingsReturn.level.json").read_bytes())
    level.update(title=details["title"], map_filename="editor-cast-patrol")
    native = level["native_mission"]
    native["mission"] = "CastPatrol"
    for key in ("mission_data", "level_data", "script"):
        resource = native[key]
        payload = (SOURCE / resource["path"]).read_bytes()
        if hashlib.sha256(payload).hexdigest() != resource["sha256"]:
            raise ValueError(f"KingsReturn checksum mismatch for {resource['path']}")
        if key == "mission_data":
            mission = json.loads(payload)
            place_actors(mission)
            payload = encode(mission)
        resource["path"] = resource["path"].replace("KingsReturn", "CastPatrol")
        resource["sha256"] = hashlib.sha256(payload).hexdigest()
        yield resource["path"], payload
    yield "Data/Levels/CastPatrol.level.json", encode(level)
    for ext in ("min", "map"):
        source = SOURCE / f"Data/Levels/Day/editor-kings-forest.{ext}.png"
        yield f"Data/Levels/Day/editor-cast-patrol.{ext}.png", source.read_bytes()


def bank_files(directory):
    for bank in [name for name, *_ in HEROES] + list(SOLDIERS):
        prefix = f"Data/Characters/{bank}.rhs.d/"
        with ZipFile(directory / f"{bank}.zip") as archive:
            archive.getinfo(prefix + "manifest.json")
            for path in sorted(archive.namelist()):
                if path.startswith(prefix) and not path.endswith("/"):
                    yield path, archive.read(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, default=ROOT / "output/cast/patrol/cast_patrol.zip"
    )
    parser.add_argument("--banks", type=Path)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output.parent) as temp:
        path = Path(temp) / "cast_patrol.zip"
        with ZipFile(path, "w") as archive:
            for name, payload in mission_files():
                archive.writestr(ZipInfo(name), payload)
            if args.banks:
                for name, payload in bank_files(args.banks):
                    archive.writestr(ZipInfo(name), payload)
        path.replace(args.output)
    print(args.output)


if __name__ == "__main__":
    main()
