"""Pack the audited campaign GLBs without colliding Sheriff filenames."""

import argparse
import base64
import csv
import json
import zipfile
from pathlib import Path


def build(models, audit, output, viewer=None):
    banks = {}
    with audit.open(newline="") as stream:
        for row in csv.DictReader(stream):
            if row["glb"] != "metadata matched":
                raise ValueError(f"Unmatched clip in {row['bank']}: {row['action']}")
            banks.setdefault(row["bank"], 0)
            banks[row["bank"]] += 1
    paths = {p.stem: p for p in models.glob("*.glb")}
    if banks.keys() != paths.keys() or len(banks) != 83 or sum(banks.values()) != 9161:
        raise ValueError("Expected the complete 83-bank campaign audit")
    tmp = output.with_suffix(".partial.zip")
    with zipfile.ZipFile(
        tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1
    ) as archive:
        for name, path in sorted(paths.items()):
            dest = "models/civilian/" if name == "Sherif" else "models/"
            data = path.read_bytes()
            if viewer:
                script = viewer / "assets" / name.encode().hex() / "model.js"
                payload = script.read_text().removeprefix("receive(").removesuffix(")")
                key, encoded, _ = json.loads("[" + payload + "]")
                if key != name or base64.b64decode(encoded, validate=True) != data:
                    raise ValueError(f"Viewer mismatch for {name}")
            archive.writestr(dest + path.name, data)
        archive.write(audit, "campaign.csv")
    with zipfile.ZipFile(tmp) as archive:
        if archive.testzip() is not None:
            raise ValueError("Model archive checksum failed")
    tmp.replace(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", type=Path, default=Path("models"))
    parser.add_argument("--audit", type=Path, default=Path("campaign.csv"))
    parser.add_argument(
        "--viewer",
        type=Path,
        help="Verify all embedded GLBs against this offline viewer",
    )
    parser.add_argument("--output", type=Path, default=Path("Campaign-GLBs.zip"))
    args = parser.parse_args()
    build(args.models, args.audit, args.output, args.viewer)
