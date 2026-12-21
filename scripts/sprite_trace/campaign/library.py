import importlib
import json
from functools import cache
from pathlib import Path

from common import walk


def module(i):
    if i < 15:
        return "stride"
    if i < 25:
        return "crouch"
    if i < 46 or 125 <= i <= 129:
        return "climb"
    if i < 56 or 91 <= i <= 97 or 108 <= i <= 114:
        return "fall"
    if i < 67 or 84 <= i <= 90:
        return "fence"
    if i < 84:
        return "strikes"
    if i < 108:
        return "archery"
    return "act"


catalog = json.loads(Path("roster.json").read_bytes())
actors = {
    "Friar Tuck": "tuck",
    "LittleJohn": "john",
    "LadyMarian": "marian",
    "Stuteley": "stute",
    "WillScarlet": "will",
    "RobinHood": None,
}


@cache
def baseclips():
    data = {}
    for i, (name, meta) in enumerate(catalog["RobinHood"]["actions"].items()):
        n = meta["poses"]
        m = importlib.import_module(module(i))
        data[name] = [
            m.pose(i, k, n) if i != 7 else (*walk(k / n), "none") for k in range(n)
        ]
    return data
