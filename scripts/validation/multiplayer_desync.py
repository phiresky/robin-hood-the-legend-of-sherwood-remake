"""Compare the first recorded client desync with its exact host checkpoint."""

import argparse
import json
import re
from pathlib import Path


DOMAINS = "mission control ai world script_domains orders scripts players feedback".split()


def domains(line):
    values = dict(re.findall(r"\b(\w+)=([0-9a-f]{16})\b", line))
    missing = set(DOMAINS) - values.keys()
    if missing:
        raise ValueError(f"missing checkpoint fields {sorted(missing)}")
    return {key: values[key] for key in DOMAINS}


def compare(host_lines, client_lines):
    # Raw samples can belong to discarded predictions. Only compare an
    # observed mismatch, keyed by both the frame and host's aggregate hash.
    for line in client_lines:
        match = re.search(
            r"multiplayer DESYNC: frame=(\d+) local=([0-9a-f]{16}) host=([0-9a-f]{16})\b", line
        )
        if match:
            frame, local, host = match.groups()
            client_domains = domains(line)
            previous = re.search(r"last_matching_frame=(\d+)", line)
            break
    else:
        raise ValueError("no client desync recorded")

    marker = f"multiplayer checkpoint role=host frame={frame} hash={host} "
    for line in host_lines:
        if marker in line:
            host_domains = domains(line)
            changes = {
                key: {"client": client_domains[key], "host": host_domains[key]}
                for key in DOMAINS
                if client_domains[key] != host_domains[key]
            }
            if not changes:
                raise ValueError("aggregate mismatch unexplained by available domains")
            return {
                "last_matching_frame": int(previous[1]) if previous else None,
                "frame": int(frame), "local": local, "host": host, "differences": changes,
            }
    raise ValueError(f"no host checkpoint for frame={frame} hash={host}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", type=Path, help="host replay.debug.log")
    parser.add_argument("client", type=Path, help="client replay.debug.log or desync description")
    args = parser.parse_args()
    try:
        with args.host.open(errors="replace") as host, args.client.open(errors="replace") as client:
            print(json.dumps(compare(host, client), indent=2))
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
