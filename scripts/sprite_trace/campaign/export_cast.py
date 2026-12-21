"""Retarget campaign motions and export one named GLB per bank."""

import argparse
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "banks", nargs="*", help="Exact bank names from the profile configuration"
    )
    parser.add_argument(
        "--all", action="store_true", help="Export every configured bank"
    )
    parser.add_argument("--output", type=Path, default=Path("models"))
    args = parser.parse_args()
    if bool(args.banks) == args.all:
        parser.error("Specify bank names or --all")
    import roster

    unknown = set(args.banks) - roster.banks.keys()
    if unknown:
        parser.error(f"Unknown banks: {sorted(unknown)}")
    from retarget import build

    for who in sorted(roster.banks) if args.all else args.banks:
        build(who, args.output)


if __name__ == "__main__":
    main()
