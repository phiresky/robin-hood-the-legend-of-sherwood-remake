"""Combine independently validated sprite banks without unpacking a second copy."""

import argparse
import json
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from campaignpack import BANKS, metadata, published

CAMPAIGN_FRAMES = 906608


def build(root, destination):
    if destination.exists():
        raise FileExistsError(destination)
    total = 0
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        path = Path(tmp) / destination.name
        with ZipFile(path, "x") as archive:
            for name, data in metadata():
                archive.writestr(
                    name,
                    data,
                    compress_type=ZIP_DEFLATED if name.endswith(".json") else 0,
                )
            for bank in sorted(BANKS):
                if not (root / "results" / (bank + ".bake.json")).is_file():
                    raise ValueError(f"{bank}: incomplete bake")
                prefix = f"Data/Characters/{published(bank)}.rhs.d/"
                with ZipFile(root / "incremental" / (bank + ".zip")) as part:
                    manifest = prefix + "manifest.json"
                    profile = json.loads(part.read(manifest))["profiles"][0]
                    expected = {manifest}
                    for row in profile["rows"]:
                        total += len(row["frames"])
                        for frame in row["frames"]:
                            expected.add(prefix + row["path"] + "/" + frame["file"])
                    if not expected.issubset(part.NameToInfo):
                        raise ValueError(f"{bank}: missing frame data")
                    for info in part.infolist():
                        if (
                            not info.filename.startswith(prefix)
                            or info.filename in archive.NameToInfo
                        ):
                            raise ValueError(f"Unexpected member {info.filename}")
                        archive.writestr(
                            info.filename,
                            part.read(info),
                            compress_type=info.compress_type,
                        )
        if total != CAMPAIGN_FRAMES:
            raise ValueError(f"Unexpected campaign frame count {total}")
        with ZipFile(path) as check:
            corrupt = check.testzip()
            if corrupt is not None:
                raise ValueError(f"Archive verification failed at {corrupt}")
        destination.hardlink_to(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    build(args.root, args.destination)
