"""Root-only guarded Croisement03 Tree25 static retention (work/final only; no library writes).

Default is a read-only dry run that writes only root-transaction-oct22-v1/dry-run.json and does
NOT take the publication lock. --apply requires --root-reviewed and --readers-quiescent, takes
library/.publication.lock (shared by every publication/retention writer), re-verifies every pin
under the lock, then installs with the shared durable backup/rename protocol, retention manifest
LAST. --rollback restores from the journal under the lock.
Row-level live checks (index row + scene pin of croisement03-tree-25) are used instead of whole
index/scene hashes because other sessions legitimately rewrite those files.
"""
from pathlib import Path
import argparse
import ast
import hashlib
import importlib.util
import json
import shutil
import sys

W = Path(__file__).resolve().parent
O = W / 'root-transaction-oct22-v1'
CORE_SHA = '1b79d5020ec58855514800d8d48b6196eefefedb19ea2ac0937245d8e609787f'
COMMIT_SOURCE_SHA = '9cb6c1e3f87c4a8c2f3f3e28a02aa28448914188b378b761508e0f14f3186ce9'
AID = 'croisement03-tree-25'


def sha(p):
    p = Path(p)
    if not p.exists():
        return None
    with p.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def protocol(lib):
    p = W / 'core/transaction.py'
    assert sha(p) == CORE_SHA, 'Shared publication core changed'
    spec = importlib.util.spec_from_file_location('retained_publication_core', p)
    core = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(core)
    core.L = lib
    core.R = lib.parents[1]
    source = W / 'core/restart44_static_transaction.py'
    assert sha(source) == COMMIT_SOURCE_SHA, 'Commit protocol source changed'
    tree = ast.parse(source.read_text())
    selected = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ['verify', 'commit']]
    assert len(selected) == 2
    ns = {'Path': Path, 'core': core, 'require': core.require, 'sha': core.sha, 'dump': core.durable_json, 'os': __import__('os')}
    exec(compile(ast.Module(body=selected, type_ignores=[]), str(source), 'exec'), ns)
    return core, ns['commit']


def main():
    a = argparse.ArgumentParser()
    a.add_argument('--apply', action='store_true')
    a.add_argument('--rollback', action='store_true')
    a.add_argument('--root-reviewed', action='store_true')
    a.add_argument('--readers-quiescent', action='store_true')
    args = a.parse_args()
    pins = json.loads((O / 'executor-pins.json').read_text())
    for p, h in pins.items():
        assert sha(p) == h, p
    plan = json.loads((O / 'plan.json').read_text())
    lib = Path(plan['library'])
    assert lib == Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/library'), lib
    assert plan['library_writes'] is False and plan['asset_ids'] == [AID]
    core, commit = protocol(lib)
    rows = plan['records']
    final_bundle = Path(plan['final_bundle'])
    final_manifest = Path(plan['final_manifest'])

    def live_rows():
        index = json.loads((lib / '3d-assets/index.json').read_text())
        found = [r for r in index['assets'] if r['id'] == AID]
        want = plan['row_level_live_checks']
        assert len(found) == 1 and found[0]['descriptor_sha256'] == want['index_row']['descriptor_sha256'], 'Index row drift'
        scene = json.loads((lib / 'scenes/croisement03.rhlos-map.json').read_text())
        refs = [r for r in scene['assetSources'] if r['id'] == AID]
        assert len(refs) == 1 and refs[0]['model_sha256'] == want['scene_ref']['model_sha256'] and \
            refs[0]['descriptor_sha256'] == want['scene_ref']['descriptor_sha256'], 'Scene pin drift'

    def verify(before=True):
        for p, h in pins.items():
            assert sha(p) == h, p
        for p in plan['proofs']:
            assert sha(p['path']) == p['sha256'], p['path']
        for path, digest in plan['protected'].items():
            assert sha(path) == digest, 'Protected drift: ' + path
        live_rows()
        for r in rows:
            target = Path(r['target'])
            assert not target.is_symlink()
            assert target == final_manifest or target.is_relative_to(final_bundle), target
            assert not target.is_relative_to(lib), 'Library write in retention plan'
            assert sha(target) == r['old_sha256' if before else 'new_sha256'], target
            assert sha(r['source']) == r['new_sha256'], r['source']
        assert rows[-1]['target'] == str(final_manifest)
        if before:
            def no_files(path):
                return not path.exists() or (path.is_dir() and not any(f.is_file() or f.is_symlink() for f in path.rglob('*')))
            assert no_files(final_bundle), 'Final bundle appeared'

    def resources():
        reserve = sum((Path(r['source']).stat().st_size if r['source'] else 0) +
                      (Path(r['target']).stat().st_size if Path(r['target']).exists() else 0) for r in rows)
        free = shutil.disk_usage(final_manifest.parent).free
        return {'free_bytes': free, 'transaction_backup_and_incoming_bytes': reserve,
                'required_free_bytes': reserve + 10 * 1024**3, 'preserves_10GiB': free >= reserve + 10 * 1024**3}

    if args.rollback:
        assert args.root_reviewed, 'Root review required'
        with core.locked():
            journal = json.loads((O / 'transaction/journal.json').read_text())
            assert journal['plan_sha256'] == sha(O / 'plan.json'), 'Journal plan mismatch'
            core.restore(journal['files'], O / 'transaction', journal)
        print('ROLLED_BACK')
        return 0

    if not args.apply:
        try:
            verify()
            status = None
        except AssertionError as error:
            status = 'STALE_REBASE_REQUIRED: ' + str(error)
        budget = resources()
        result = {'status': status or ('DRY_RUN_PASS' if budget['preserves_10GiB'] else 'RESOURCE_GUARD_REFUSED'),
                  'asset_ids': [AID], 'records': len(rows), 'by_kind': plan['counts']['by_kind'],
                  'retained_prior_assets': plan['counts']['retained_prior_assets'],
                  'prior_file_records_preserved': plan['counts']['retained_prior_file_records'],
                  'plan_sha256': sha(O / 'plan.json'), 'resources': budget, 'publication_lock_taken': False,
                  'library_writes': False, 'canonical_writes': False}
        (O / 'dry-run.json').write_text(json.dumps(result, indent=2) + '\n')
        print(json.dumps(result), flush=True)
        return 0 if result['status'] == 'DRY_RUN_PASS' else 2

    assert args.root_reviewed and args.readers_quiescent, 'Root review and quiescent readers required'
    with core.locked():
        verify()
        budget = resources()
        assert budget['preserves_10GiB'], budget
        for r in rows:
            Path(r['target']).parent.mkdir(parents=True, exist_ok=True)
        commit(rows, O / 'transaction', sha(O / 'plan.json'), lambda: verify(), lambda: verify(False))
        (O / 'installed.json').write_text(json.dumps({
            'status': 'INSTALLED_TREE25_STATIC_RETENTION', 'plan_sha256': sha(O / 'plan.json'), 'asset_ids': [AID],
            'retention_manifest_sha256': sha(final_manifest), 'library_writes': False, 'whole_map_complete': False}, indent=2) + '\n')
    print('INSTALLED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
