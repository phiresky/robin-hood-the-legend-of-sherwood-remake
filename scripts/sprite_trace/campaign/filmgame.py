"""Record a paused local CastDrill session via the debug HTTP API."""

import argparse
import time
from pathlib import Path

import requests

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument(
    "--port",
    type=int,
    required=True,
    help="Local debug port of a paused CastDrill mission",
)
url = f"http://127.0.0.1:{parser.parse_args().port}"
Path("film/game").mkdir(parents=True, exist_ok=True)
for _ in range(760):
    try:
        r = requests.get(url + "/engine-dump", timeout=5)
        if r.ok and "world" in r.json():
            break
    except requests.exceptions.RequestException:
        pass
    time.sleep(1)
else:
    raise RuntimeError("No game session")


def shot(n):
    a = requests.get(url + "/screenshot?hide_ui=1&w=1280&h=900", timeout=90)
    a.raise_for_status()
    Path(n + ".png").write_bytes(a.content)


pcs = [i for i, e in enumerate(r.json()["world"]["entities"]) if e and "Pc" in e]
print(pcs, flush=True)
if len(pcs) != 6:
    raise RuntimeError("Expected all six heroes in CastDrill")


def rpc(cmd, d):
    r = requests.post(url + "/" + cmd, json=d, timeout=90)
    r.raise_for_status()
    if r.json().get("ok") is False:
        raise RuntimeError("Engine rejected " + cmd)


for i in pcs:
    rpc("command", {"SelectPc": {"pc_id": {"Pc": i}, "append": i != pcs[0]}})
rpc("step-forward", {"n": 1})
rpc(
    "command",
    {
        "GroupMove": {
            "actors": [{"Pc": i} for i in pcs],
            "destination": {"x": 1350, "y": 1510},
            "running": False,
            "show_marker": True,
            "goal_override": None,
            "goal_sector_index_override": None,
            "door_route_override": None,
            "recorded_gate_routes": [],
            "recorded_failed_gate_routes": [],
        }
    },
)
for k in range(160):
    if k == 90:
        rpc(
            "command",
            {
                "GroupMove": {
                    "actors": [{"Pc": i} for i in pcs],
                    "destination": {"x": 1120, "y": 1280},
                    "running": True,
                    "show_marker": True,
                    "goal_override": None,
                    "goal_sector_index_override": None,
                    "door_route_override": None,
                    "recorded_gate_routes": [],
                    "recorded_failed_gate_routes": [],
                }
            },
        )
    rpc("step-forward", {"n": 1})
    shot(f"film/game/{k:03d}")
