"""Root-only guarded publication of the reviewed Tree18 stage. Default is read-only."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil


def sha(path):
    if not path.exists():
        return None
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(value, indent=2) + '\n')
    os.replace(tmp, path)


def install(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + '.tree18-install-tmp')
    if tmp.exists():
        raise RuntimeError(f'Unexpected pending temporary file: {tmp}')
    # Separate inode: subsequent canonical edits cannot mutate frozen evidence.
    shutil.copy2(source, tmp)
    os.replace(tmp, target)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('plan', type=Path)
    ap.add_argument('--canonical-root', required=True, type=Path)
    ap.add_argument('--backup', required=True, type=Path)
    ap.add_argument('--execute-root-reviewed', action='store_true')
    ap.add_argument('--rollback', action='store_true')
    args = ap.parse_args()
    plan = json.loads(args.plan.read_text())
    root = args.canonical_root.resolve()
    assert str(root) == plan['canonical_root'], 'Wrong canonical checkout'
    assert '.worktrees' not in root.parts, 'Root execution only'
    # Same flock protocol as refinement/promote_staged_publication.py.
    with (root / 'level-editor/library/.publication.lock').open('a+b') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        transact(args, plan, root)


def checked_target(root, relative):
    value = Path(relative)
    assert not value.is_absolute() and '..' not in value.parts and '.' not in value.parts
    target = root / value
    assert target.parent.resolve().is_relative_to(root), f'Parent escapes canonical root: {target}'
    assert not target.is_symlink(), f'Symlink destination: {target}'
    return target


def transact(args, plan, root):
    backup = args.backup.resolve()
    journal = backup / 'journal.json'
    if args.rollback:
        assert args.execute_root_reviewed, 'Rollback requires explicit root execution'
        rows = json.loads(journal.read_text())['rows']
        restore_bytes = sum((backup / row['target']).stat().st_size for row in rows if row['before'] is not None)
        assert shutil.disk_usage(root).free >= restore_bytes + 10 * 1024**3, 'Rollback disk reserve insufficient'
        for row in reversed(rows):
            target = checked_target(root, row['target'])
            if sha(target) == row['before']:
                continue
            assert sha(target) == row['after'], f'Rollback refuses changed file: {target}'
            if row['before'] is None:
                target.unlink()
            else:
                source = backup / row['target']
                assert sha(source) == row['before']
                install(source, target)
        print('ROLLBACK_COMPLETE')
        return
    for pin in plan['proof_pins']:
        assert sha(Path(pin['path'])) == pin['sha256'], f'Changed proof: {pin["path"]}'
    rows = []
    for row in plan['files']:
        target = checked_target(root, row['target'])
        assert not target.is_symlink(), f'Symlink destination: {target}'
        assert sha(Path(row['source'])) == row['after'], f'Changed staged file: {row["source"]}'
        current = sha(target)
        allowed = row['before']
        assert current == allowed or (row['allow_identical_existing'] and current == row['after']), f'Stale destination: {target}; got {current}, expected {allowed}'
        if current != row['after']:
            rows.append({**row, 'before': current})
    install_bytes = sum(Path(row['source']).stat().st_size for row in rows)
    backup_bytes = sum((root / row['target']).stat().st_size for row in rows if row['before'] is not None)
    required = install_bytes + backup_bytes + 10 * 1024**3
    available = shutil.disk_usage(root).free
    assert available >= required, f'Disk guard: {available} free, require {required} including install/backups and 10 GiB reserve'
    print(json.dumps({'status': 'PREFLIGHT_PASS', 'changes': len(rows), 'install_bytes': install_bytes, 'backup_bytes': backup_bytes, 'required_free_bytes': required, 'available_bytes': available}))
    if not args.execute_root_reviewed:
        return
    assert not backup.exists(), 'Use a fresh backup directory'
    backup.mkdir(parents=True)
    # Back up every replaced file before any publication; a complete write-ahead journal
    # lets rollback recover from interruption between replacement and receipt update.
    for row in rows:
        if row['before'] is not None:
            dst = backup / row['target']
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(root / row['target'], dst)
            assert sha(dst) == row['before']
    save(journal, {'status': 'PREPARED', 'rows': rows})
    for row in rows:
        target = checked_target(root, row['target'])
        assert sha(target) == row['before'], f'Concurrent writer: {target}'
        install(Path(row['source']), target)
        assert sha(target) == row['after']
    save(journal, {'status': 'PUBLISHED', 'rows': rows})
    print('PUBLISHED_TREE18_SCOPED_ONLY')


if __name__ == '__main__':
    main()
