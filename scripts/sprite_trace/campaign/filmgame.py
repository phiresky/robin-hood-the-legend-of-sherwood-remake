"""Record a paused local CastPatrol session via the debug HTTP API."""

import argparse
import time
from pathlib import Path

import requests

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument(
    "--port",
    type=int,
    required=True,
    help="Local debug port of a paused CastPatrol mission",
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
if len(pcs) != 4:
    raise RuntimeError("Expected all four heroes in CastPatrol")


def rpc(cmd, d):
    r = requests.post(url + "/" + cmd, json=d, timeout=90)
    r.raise_for_status()
    if r.json().get("ok") is False:
        raise RuntimeError("Engine rejected " + cmd)


rpc("command", {"CenterCameraOnPoint": {"point": {"x": 680, "y": 530}}})
rpc("step-forward", {"n": 1, "auto_dismiss": True})
rpc(
    "command",
    {
        "GroupMove": {
            "actors": [{"Pc": i} for i in pcs],
            "destination": {"x": 430, "y": 660},
            "running": False,
            "show_marker": False,
            "goal_override": None,
            "goal_sector_index_override": None,
            "door_route_override": None,
            "recorded_gate_routes": [],
            "recorded_failed_gate_routes": [],
        }
    },
)
for k in range(110):
    rpc("step-forward", {"n": 1, "auto_dismiss": True})
    shot(f"film/game/{k:03d}")
