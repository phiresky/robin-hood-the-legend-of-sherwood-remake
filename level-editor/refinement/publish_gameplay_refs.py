"""Migrate legacy catalog rows that embed masked gameplay to hash-pinned gameplay references.

Usage: publish_gameplay_refs.py <publication-dir> [--seal | --apply | --rollback]

Default is read-only (reports what would change). --seal writes <dir>/sealed/{index.json,plan.json}
pinned to the current live catalog; --apply (user) replaces level-editor/library/3d-assets/index.json
with the sealed catalog under the shared publication locks, keeping a backup in <dir>/transaction/;
--rollback restores that backup while the live catalog is still the installed one.

Only `editor` and `gameplay_ref` of rows whose descriptor gameplay has typed masks change; descriptors,
models and every other row stay byte-identical in meaning. Requires editor code that resolves
`gameplay_ref` (projection-library withGameplay) to be deployed before the catalog is replaced.
"""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from asset_index import editor_descriptor, encoded, gameplay_ref, validate_asset_index  # noqa: E402
from render_slots import POOL  # noqa: E402

R = HERE.parents[1]
L = A = INDEX = None  # set from --library in main()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require_reader_support():
    """The editor must understand gameplay references before rows lose their embedded gameplay."""
    for path, marker in [(R / 'level-editor/app/src/projection-library.ts', 'export async function withGameplay'),
                         (R / 'level-editor/shared/src/validation.ts', 'gameplay is both embedded and referenced')]:
        if marker not in path.read_text():
            raise SystemExit(f'Editor code lacks gameplay reference support: {path}')


def migrated(raw):
    """Return (catalog, rewritten ids); legacy rows must still match their pinned descriptors."""
    index = json.loads(raw)
    rewritten = []
    for entry in index['assets']:
        if 'gameplay_ref' in entry:
            continue
        descriptor_bytes = (A / entry['descriptor']).read_bytes()
        if digest(descriptor_bytes) != entry['descriptor_sha256']:
            raise SystemExit(f'Descriptor changed since its catalog row: {entry["id"]}')
        descriptor = json.loads(descriptor_bytes)
        reference = gameplay_ref(descriptor, entry['descriptor'], entry['descriptor_sha256'])
        if reference is None:
            continue
        if entry.get('editor') != editor_descriptor(descriptor, embed_gameplay=True):
            raise SystemExit(f'Legacy row does not match its descriptor: {entry["id"]}')
        entry['editor'] = editor_descriptor(descriptor)
        entry['gameplay_ref'] = reference
        rewritten.append(entry['id'])
    validate_asset_index(A, index)
    return index, rewritten


def atomic_write(target, data):
    fd, name = tempfile.mkstemp(prefix='.index.json-gameplay-refs-', suffix='.tmp', dir=target.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(name, 0o644)
        os.replace(name, target)
    finally:
        Path(name).unlink(missing_ok=True)


def locks(pool):
    held = []
    for path in [pool / 'browser.lock', L / '.publication.lock', A / '.publication.lock']:
        stream = path.open('a+')
        fcntl.flock(stream, fcntl.LOCK_EX)
        held.append(stream)
    return held


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('publication', type=Path)
    parser.add_argument('--library', type=Path, default=R / 'level-editor/library')
    parser.add_argument('--lock-pool', type=Path, default=POOL, help=argparse.SUPPRESS)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--seal', action='store_true')
    mode.add_argument('--apply', action='store_true')
    mode.add_argument('--rollback', action='store_true')
    args = parser.parse_args()
    global L, A, INDEX
    L = args.library.resolve()
    A = L / '3d-assets'
    INDEX = A / 'index.json'
    P = args.publication.resolve()
    sealed, transaction = P / 'sealed', P / 'transaction'
    require_reader_support()
    if not (args.seal or args.apply or args.rollback):
        raw = INDEX.read_bytes()
        index, rewritten = migrated(raw)
        print(json.dumps({'status': 'READ_ONLY', 'rows': len(rewritten), 'live_bytes': len(raw),
                          'migrated_bytes': len(encoded(index))}))
        return
    held = locks(args.lock_pool)
    try:
        raw = INDEX.read_bytes()
        if args.seal:
            index, rewritten = migrated(raw)
            data = encoded(index)
            P.mkdir(parents=True, exist_ok=True)
            sealed.mkdir(exist_ok=False)
            (sealed / 'index.json').write_bytes(data)
            plan = {'target': str(INDEX), 'old': digest(raw), 'new': digest(data), 'rows': rewritten,
                    'old_bytes': len(raw), 'new_bytes': len(data), 'executor_sha256': digest(Path(__file__).read_bytes())}
            (sealed / 'plan.json').write_text(json.dumps(plan, indent=2) + '\n')
            print('SEALED', len(rewritten), 'rows', f'{len(raw)} -> {len(data)} bytes')
            return
        plan = json.loads((sealed / 'plan.json').read_text())
        if args.rollback:
            installed = json.loads((transaction / 'installed.json').read_text())
            assert installed['plan_sha256'] == digest((sealed / 'plan.json').read_bytes())
            if digest(raw) != plan['new']:
                raise SystemExit('Live catalog changed after installation; refuse rollback')
            backup = (transaction / 'index.json.backup').read_bytes()
            assert digest(backup) == plan['old']
            atomic_write(INDEX, backup)
            (transaction / 'rolled-back.json').write_text(json.dumps({'status': 'ROLLED_BACK'}) + '\n')
            print('ROLLED_BACK')
            return
        assert plan['executor_sha256'] == digest(Path(__file__).read_bytes()), 'Executor changed since sealing'
        if digest(raw) != plan['old']:
            raise SystemExit('Live catalog changed since sealing; reseal')
        data = (sealed / 'index.json').read_bytes()
        assert digest(data) == plan['new']
        transaction.mkdir(exist_ok=False)
        shutil.copyfile(INDEX, transaction / 'index.json.backup')
        assert digest((transaction / 'index.json.backup').read_bytes()) == plan['old']
        try:
            atomic_write(INDEX, data)
            assert digest(INDEX.read_bytes()) == plan['new']
            validate_asset_index(A, json.loads(INDEX.read_bytes()))
        except BaseException:
            atomic_write(INDEX, (transaction / 'index.json.backup').read_bytes())
            (transaction / 'rollback.json').write_text(json.dumps({'status': 'RESTORED_AFTER_FAILURE'}) + '\n')
            raise
        (transaction / 'installed.json').write_text(json.dumps({
            'status': 'INSTALLED_GAMEPLAY_REFERENCES', 'rows': len(plan['rows']),
            'plan_sha256': digest((sealed / 'plan.json').read_bytes())}, indent=2) + '\n')
        print('INSTALLED', len(plan['rows']), 'rows', f'{plan["old_bytes"]} -> {plan["new_bytes"]} bytes')
    finally:
        for stream in reversed(held):
            fcntl.flock(stream, fcntl.LOCK_UN)
            stream.close()


if __name__ == '__main__':
    main()
