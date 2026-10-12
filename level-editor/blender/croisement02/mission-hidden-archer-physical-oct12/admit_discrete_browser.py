"""Root-only admission with immutable input checks and explicit terminal receipts."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def verify(request, request_path, request_sha):
    errors = []
    for name, expected in [(str(request_path), request_sha), *request['pins'].items()]:
        try:
            if digest(name) != expected:
                errors.append({'path': name, 'error': 'SHA256 changed'})
        except OSError as error:
            errors.append({'path': name, 'error': str(error)})
    if errors:
        raise RuntimeError('Input verification failed: ' + json.dumps(errors))
    return {'checked': len(request['pins']) + 1, 'request_sha256': request_sha}


def resource_status(base, guards):
    available = int(next(line.split()[1] for line in Path('/proc/meminfo').read_text().splitlines()
                         if line.startswith('MemAvailable:'))) * 1024
    free = shutil.disk_usage(base).free
    return (available >= guards['minimum_available_ram_bytes'] and free >= guards['minimum_free_disk_bytes'],
            {'available_ram_bytes': available, 'free_disk_bytes': free, **guards})


def checked_pool(request, supplied):
    expected = Path(request['authoritative_pool'])
    if supplied is None or not expected.is_absolute() or not expected.is_dir():
        raise RuntimeError('Existing authoritative pool required')
    if supplied.resolve() != expected.resolve():
        raise RuntimeError('Pool differs from the authoritative shared pool')
    return expected


def run(base, supplied_pool, acquire):
    request_path = base / 'browser-request.json'
    request_sha = digest(request_path)
    request = json.loads(request_path.read_text())
    receipt_path = base / 'admission-terminal.json'
    receipt = {'status': 'RUNNING', 'started_ns': time.time_ns(), 'browser_started': False,
               'locks_acquired': False, 'locks_released': False, 'checks': {}, 'errors': [],
               'request_sha256': request_sha, 'pool': request['authoritative_pool']}
    with receipt_path.open('x') as file:
        json.dump(receipt, file, indent=2)
    handles = []
    def event(stage, detail):
        with (base / 'admission-events.jsonl').open('a') as file:
            file.write(json.dumps({'stage': stage, 'time_ns': time.time_ns(), **detail}) + '\n')
        print(stage, json.dumps(detail), flush=True)
    try:
        pool = checked_pool(request, supplied_pool)
        receipt['checks']['before_admission'] = verify(request, request_path, request_sha)
        ready, detail = resource_status(base, request['resource_guards'])
        receipt['checks']['before_resources'] = detail
        if not ready:
            raise RuntimeError('Insufficient disk or RAM before admission')
        handles = acquire(pool, 4, lambda: resource_status(base, request['resource_guards']), event)
        receipt['locks_acquired'] = True
        receipt['checks']['after_admission'] = verify(request, request_path, request_sha)
        ready, detail = resource_status(base, request['resource_guards'])
        receipt['checks']['admitted_resources'] = detail
        if not ready:
            raise RuntimeError('Insufficient disk or RAM after admission')
        env = dict(os.environ, ARCHER_DISCRETE_BROWSER_ADMITTED='1')
        receipt['runner_started'] = True
        receipt['browser_started'] = None
        child = subprocess.run(['node', request['runner'], str(base)], cwd=request['root'], env=env)
        receipt['child_exit_code'] = child.returncode
        if child.returncode != 0:
            raise RuntimeError('Browser runner failed with exit code ' + str(child.returncode))
        final = json.loads((base/'captures/process-final.json').read_text())
        if final != {'browserClosed': True, 'serverClosed': True}:
            raise RuntimeError('Browser/server closure was not confirmed')
        runtime_path = base/'captures/runtime.json'
        runtime = json.loads(runtime_path.read_text())
        if (runtime['status'] != 'PASS_ACTUAL_PRODUCTION_DISCRETE_LIFECYCLE_PENDING_VISUAL_REVIEW'
                or len(runtime['results']) != request['expected_occurrences']
                or len(runtime['images']) != request['expected_captures']):
            raise RuntimeError('Incomplete lifecycle output')
        for image, expected in runtime['images'].items():
            if digest(image) != expected:
                raise RuntimeError('Capture output changed: ' + image)
        receipt['browser_started'] = True
        receipt['output'] = {'runtime': str(runtime_path), 'sha256': digest(runtime_path),
                             'images': len(runtime['images']), 'closure': final}
    except BaseException as error:
        receipt['errors'].append(repr(error))
    finally:
        try:
            receipt['checks']['after_run'] = verify(request, request_path, request_sha)
        except BaseException as error:
            receipt['errors'].append('Post-run: ' + repr(error))
        for handle in handles:
            handle.close()
        receipt['locks_released'] = True
        receipt['finished_ns'] = time.time_ns()
        receipt['status'] = 'FAIL' if receipt['errors'] else 'PASS_RUNTIME_PENDING_VISUAL_REVIEW'
        receipt_path.write_text(json.dumps(receipt, indent=2) + '\n')
        event('terminal', {'status': receipt['status'], 'errors': receipt['errors']})
    return 1 if receipt['errors'] else 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--run', action='store_true')
    parser.add_argument('--pool', type=Path)
    args = parser.parse_args()
    base = Path(__file__).resolve().parent
    request_path = base/'browser-request.json'
    request = json.loads(request_path.read_text())
    if not args.run:
        print('PREFLIGHT_PASS', json.dumps(verify(request, request_path, digest(request_path))))
        print('RESOURCE_STATUS', json.dumps(resource_status(base, request['resource_guards'])))
        return 0
    from exclusive_pool import acquire_exclusive
    return run(base, args.pool, acquire_exclusive)


if __name__ == '__main__':
    sys.exit(main())
