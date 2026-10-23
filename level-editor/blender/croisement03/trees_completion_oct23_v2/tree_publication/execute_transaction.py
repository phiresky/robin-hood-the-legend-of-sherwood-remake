"""Root-only guarded publication of the 8 approved Tree02-09 wood assets + 13-group replacement (+ additive retention).

Default: read-only dry run (writes only root-transaction-oct23-v1/dry-run.json; no lock).
--apply requires --root-reviewed and --readers-quiescent: takes library/.publication.lock, re-verifies
every pin under the lock, installs with the shared durable backup/rename protocol (index LAST), then
post-checks the index, the strict stored-map load and gameplay digests (validate.mjs) against the
prepared private validation. --rollback restores from the journal under the lock.
"""
from pathlib import Path
import argparse, ast, hashlib, importlib.util, json, shutil, subprocess, sys
W = Path(__file__).resolve().parent
_TX = next((a.split('=', 1)[1] for a in sys.argv[1:] if a.startswith('--transaction=')), 'root-transaction-oct23-v1')
O = W / _TX
CORE_SHA = '1b79d5020ec58855514800d8d48b6196eefefedb19ea2ac0937245d8e609787f'
COMMIT_SOURCE_SHA = '9cb6c1e3f87c4a8c2f3f3e28a02aa28448914188b378b761508e0f14f3186ce9'
IDS = [f'croisement03-tree-{t:02}' for t in range(2, 10)]


def sha(p):
    p = Path(p)
    if not p.exists(): return None
    with p.open('rb') as f: return hashlib.file_digest(f, 'sha256').hexdigest()


def protocol(lib):
    p = W / 'core/transaction.py'; assert sha(p) == CORE_SHA, 'Shared publication core changed'
    spec = importlib.util.spec_from_file_location('retained_publication_core', p); core = importlib.util.module_from_spec(spec); spec.loader.exec_module(core)
    core.L = lib; core.R = lib.parents[1]
    source = W / 'core/restart44_static_transaction.py'; assert sha(source) == COMMIT_SOURCE_SHA, 'Commit protocol source changed'
    tree = ast.parse(source.read_text()); selected = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ['verify', 'commit']]; assert len(selected) == 2
    ns = {'Path': Path, 'core': core, 'require': core.require, 'sha': core.sha, 'dump': core.durable_json, 'os': __import__('os')}
    exec(compile(ast.Module(body=selected, type_ignores=[]), str(source), 'exec'), ns); return core, ns['commit']


def main():
    a = argparse.ArgumentParser(); a.add_argument('--transaction', default='root-transaction-oct23-v1')
    for f in ('--apply', '--rollback', '--root-reviewed', '--readers-quiescent'): a.add_argument(f, action='store_true')
    args = a.parse_args()
    pins = json.loads((O / 'executor-pins.json').read_text())
    for p, h in pins.items(): assert sha(p) == h, p
    plan = json.loads((O / 'plan.json').read_text()); lib = Path(plan['library'])
    assert lib == Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/library') and plan['asset_ids'] == IDS
    core, commit = protocol(lib); rows = plan['records']
    index = lib / '3d-assets/index.json'; scene = lib / 'scenes/croisement03.rhlos-map.json'
    final_bundle = Path(plan['final_bundle']); final_manifest = Path(plan['final_manifest'])
    allowed_dirs = [lib / '3d-assets/croisement03' / aid for aid in IDS]

    def verify(before=True):
        for p, h in pins.items(): assert sha(p) == h, p
        for p in plan['proofs']: assert sha(p['path']) == p['sha256'], p['path']
        for path, digest in plan['protected'].items(): assert sha(path) == digest, 'Protected drift: ' + path
        for r in rows:
            t = Path(r['target']); assert not t.is_symlink()
            assert t in (index, scene, final_manifest) or t.is_relative_to(final_bundle) or any(t.is_relative_to(d) for d in allowed_dirs), t
            assert sha(t) == r['old_sha256' if before else 'new_sha256'], 'STALE (rebase required): ' + str(t)
            assert sha(r['source']) == r['new_sha256'], r['source']
        assert rows[-1]['target'] == str(index)
        if before:
            for d in allowed_dirs + [final_bundle]: assert not d.exists() or not any(f.is_file() for f in d.rglob('*')), 'Target appeared: ' + str(d)

    def resources():
        reserve = sum((Path(r['source']).stat().st_size if r['source'] else 0) + (Path(r['target']).stat().st_size if Path(r['target']).exists() else 0) for r in rows)
        free = shutil.disk_usage(lib).free
        return dict(free_bytes=free, transaction_backup_and_incoming_bytes=reserve, required_free_bytes=reserve + 10 * 1024**3, preserves_10GiB=free >= reserve + 10 * 1024**3)

    if args.rollback:
        assert args.root_reviewed
        with core.locked():
            journal = json.loads((O / 'transaction/journal.json').read_text()); assert journal['plan_sha256'] == sha(O / 'plan.json')
            core.restore(journal['files'], O / 'transaction', journal)
        print('ROLLED_BACK'); return 0
    if not args.apply:
        try:
            verify(); status = None
        except AssertionError as e:
            status = 'STALE_REBASE_REQUIRED: ' + str(e)
        budget = resources()
        result = dict(status=status or ('DRY_RUN_PASS' if budget['preserves_10GiB'] else 'RESOURCE_GUARD_REFUSED'), asset_ids=IDS, records=len(rows),
                      by_kind=plan['counts']['by_kind'], retained_prior_assets=plan['counts']['retained_prior_assets'],
                      prior_file_records_preserved=plan['counts']['retained_prior_file_records'], plan_sha256=sha(O / 'plan.json'), resources=budget,
                      private_validation=json.loads(Path(plan.get('private_validation', W / 'private-validation.json')).read_text())['status'], publication_lock_taken=False, canonical_writes=False)
        (O / 'dry-run.json').write_text(json.dumps(result, indent=2) + '\n'); print(json.dumps(result), flush=True)
        return 0 if result['status'] == 'DRY_RUN_PASS' else 2
    assert args.root_reviewed and args.readers_quiescent, 'Root review and quiescent readers required'
    with core.locked():
        verify(); budget = resources(); assert budget['preserves_10GiB'], budget
        for r in rows: Path(r['target']).parent.mkdir(parents=True, exist_ok=True)

        def postcheck():
            verify(False)
            sys.path.insert(0, str(lib.parent / 'refinement')); from asset_index import validate_asset_index
            validate_asset_index(lib / '3d-assets', json.loads(index.read_text()))
            prior = json.loads(Path(plan.get('private_validation', W / 'private-validation.json')).read_text())
            subprocess.run(['prlimit', '--as=8589934592', 'node', '--max-old-space-size=4096', str(W.parent / 'integration/validate.mjs'), str(scene), str(lib),
                            plan.get('baseline_map', str(W / 'baseline/croisement03.rhlos-map.json')), plan.get('baseline_library', str(W / 'baseline-library')), str(O / 'installed-validation.json')], cwd=lib.parent, check=True)
            post = json.loads((O / 'installed-validation.json').read_text())
            assert post['status'].startswith('PASS') and post['staged']['sight_sha256'] == prior['staged']['sight_sha256'] and post['staged']['groups'] == prior['staged']['groups'], 'Installed validation differs from private'
        commit(rows, O / 'transaction', sha(O / 'plan.json'), lambda: verify(), postcheck)
        (O / 'installed.json').write_text(json.dumps(dict(status='INSTALLED_8_TREES02_09_BROWSER_PENDING', plan_sha256=sha(O / 'plan.json'), asset_ids=IDS,
                                                          scene_sha256=sha(scene), index_sha256=sha(index), retention_manifest_sha256=sha(final_manifest), whole_map_complete=False), indent=2) + '\n')
    print('INSTALLED'); return 0


if __name__ == '__main__':
    sys.exit(main())
