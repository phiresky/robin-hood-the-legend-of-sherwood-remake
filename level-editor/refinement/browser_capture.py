"""Run one comparison batch under a shared browser lease.

Each fixture supplies capture.mjs alongside its map page. The driver accepts
an output directory, a page query and the timeout in seconds.
"""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import time

from render_slots import browser_slot

EDITOR = Path(__file__).resolve().parents[1]


def capture(driver, output, query, timeout):
    command = ['node', str(driver), output, query, str(max(1, timeout - 30))]
    start = time.monotonic()
    with subprocess.Popen(command, cwd=EDITOR, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, start_new_session=True) as process:
        try:
            log, _ = process.communicate(timeout=timeout)
            code = process.returncode
        except subprocess.TimeoutExpired:
            # Stop this driver's Chromium children before returning its slot.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            log, _ = process.communicate()
            log += f'\nTIMEOUT after {timeout}s'
            code = 124
    return dict(out=output, query=query, exit=code,
                seconds=round(time.monotonic() - start, 1), tail=log[-2500:])


def run_batch(driver, ledger, argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('jobs', nargs='+', metavar='OUTPUT=QUERY')
    parser.add_argument('--timeout', type=int, default=600)
    args = parser.parse_args(argv)
    jobs = []
    for spec in args.jobs:
        output, _, query = spec.partition('=')
        if not output or not query:
            parser.error('expected OUTPUT=QUERY')
        jobs.append((str((EDITOR / output).resolve()), query))

    waiting = time.monotonic()
    records = []
    with browser_slot(*(output for output, _ in jobs)) as slot:
        start = time.monotonic()
        for output, query in jobs:
            result = capture(driver, output, query, args.timeout)
            records.append(result)
            print(output, 'exit', result['exit'], result['seconds'], 's', flush=True)
            if result['exit']:
                print(result['tail'], flush=True)
        held = time.monotonic() - start

    entry = dict(slot=slot, lock_wait_s=round(start - waiting, 1),
                 lock_held_s=round(held, 1), jobs=records)
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with ledger.open('a') as stream:
        stream.write(json.dumps(entry) + '\n')
    return 3 if any(row['exit'] for row in records) else 0
