"""Root-only guarded LIBRARY publication of the Crossings03 archer01 south-path placeholder mission state (PREPARED, NOT APPLIED).
Default: read-only dry run (no lock, writes only root-transaction/dry-run.json).
--apply --root-reviewed --readers-quiescent: takes library/.publication.lock, re-verifies every pin, installs with the
shared durable backup/rename protocol (index.json LAST), then validates the installed contracts with the shared runtime
validator. --rollback restores from the journal. Reuses the pinned shared core (transaction.py / restart44 commit).
"""
from pathlib import Path
import argparse, ast, hashlib, importlib.util, json, shutil, subprocess, sys
W = Path(__file__).resolve().parent; O = W / 'root-transaction'
CORE_SHA = '1b79d5020ec58855514800d8d48b6196eefefedb19ea2ac0937245d8e609787f'; COMMIT_SOURCE_SHA = '9cb6c1e3f87c4a8c2f3f3e28a02aa28448914188b378b761508e0f14f3186ce9'
def sha(p):
    p = Path(p)
    if not p.exists(): return None
    with p.open('rb') as f: return hashlib.file_digest(f, 'sha256').hexdigest()
def protocol(lib):
    p = W / 'core/transaction.py'; assert sha(p) == CORE_SHA, 'Shared publication core changed'
    spec = importlib.util.spec_from_file_location('retained_publication_core', p); core = importlib.util.module_from_spec(spec); spec.loader.exec_module(core); core.L = lib; core.R = lib.parents[1]
    src = W / 'core/restart44_static_transaction.py'; assert sha(src) == COMMIT_SOURCE_SHA, 'Commit protocol source changed'
    sel = [n for n in ast.parse(src.read_text()).body if isinstance(n, ast.FunctionDef) and n.name in ('verify', 'commit')]; assert len(sel) == 2
    ns = {'Path': Path, 'core': core, 'require': core.require, 'sha': core.sha, 'dump': core.durable_json, 'os': __import__('os')}
    exec(compile(ast.Module(body=sel, type_ignores=[]), str(src), 'exec'), ns); return core, ns['commit']
def main():
    a = argparse.ArgumentParser(); a.add_argument('--apply', action='store_true'); a.add_argument('--rollback', action='store_true')
    a.add_argument('--root-reviewed', action='store_true'); a.add_argument('--readers-quiescent', action='store_true'); args = a.parse_args()
    pins = json.loads((O / 'executor-pins.json').read_text())
    for p, h in pins.items(): assert sha(p) == h, p
    plan = json.loads((W / 'plan.json').read_text()); lib = Path(plan['library']); core, commit = protocol(lib)
    rows = plan['records']; index = lib / 'mission-states/index.json'; bundle = Path(plan['final_bundle']); libdirs = [Path(d) for d in plan['library_dirs']]; final_rt = Path(plan['final_retention'])
    assert len(rows) == plan['counts']['records'] and rows[-1]['target'] == str(index), 'index must be the LAST record'
    def verify(before=True):
        for p, h in pins.items(): assert sha(p) == h, p
        for p in plan['proofs']: assert sha(p['path']) == p['sha256'], p['path']
        for path, digest in plan['protected'].items(): assert sha(path) == digest, 'Protected drift: ' + path
        for r in rows:
            t = Path(r['target']); assert not t.is_symlink()
            assert t in (index, final_rt) or any(t.is_relative_to(d) for d in libdirs) or t.is_relative_to(bundle), t
            assert sha(t) == (r['old_sha256'] if before else r['new_sha256']), t
            assert sha(r['source']) == r['new_sha256'], r['source']
        if before:
            def no_files(path): return not path.exists() or not any(f.is_file() for f in path.rglob('*'))
            assert no_files(bundle) and no_files(libdirs[0]), 'Target directory appeared'
    def resources():
        reserve = sum(Path(r['source']).stat().st_size + (Path(r['target']).stat().st_size if Path(r['target']).exists() else 0) for r in rows); free = shutil.disk_usage(lib).free
        return {'free_bytes': free, 'transaction_backup_and_incoming_bytes': reserve, 'required_free_bytes': reserve + 10 * 1024**3, 'preserves_10GiB': free >= reserve + 10 * 1024**3}
    if args.rollback:
        assert args.root_reviewed
        with core.locked():
            j = json.loads((O / 'transaction/journal.json').read_text()); assert j['plan_sha256'] == sha(W / 'plan.json')
            core.restore(j['files'], O / 'transaction', j)
        print('ROLLED_BACK'); return 0
    if not args.apply:
        verify(); b = resources()
        res = {'status': 'DRY_RUN_PASS' if b['preserves_10GiB'] else 'RESOURCE_GUARD_REFUSED', 'records': len(rows), 'by_kind': plan['counts']['by_kind'], 'index_last': rows[-1]['target'],
               'index_rows_added': len(plan['index_rows_added']), 'live_index_sha256': sha(index), 'plan_sha256': sha(W / 'plan.json'), 'resources': b, 'publication_lock_taken': False, 'canonical_writes': False}
        (O / 'dry-run.json').write_text(json.dumps(res, indent=2) + '\n'); print(json.dumps(res)); return 0 if b['preserves_10GiB'] else 2
    assert args.root_reviewed and args.readers_quiescent
    with core.locked():
        verify(); assert resources()['preserves_10GiB']
        for r in rows: Path(r['target']).parent.mkdir(parents=True, exist_ok=True)
        def postcheck():
            verify(False)
            subprocess.run(['node', '--experimental-strip-types', str(W / 'validate_installed.mjs'), str(lib), str(W / 'plan.json'), str(O / 'installed-validation.json')], cwd=lib.parent, check=True)
        commit(rows, O / 'transaction', sha(W / 'plan.json'), verify, postcheck)
        (O / 'installed.json').write_text(json.dumps({'status': 'INSTALLED_C3_ARCHER01_PLACEHOLDER_STATE_BROWSER_PENDING', 'plan_sha256': sha(W / 'plan.json'), 'index_sha256': sha(index)}, indent=2) + '\n')
    print('INSTALLED'); return 0
if __name__ == '__main__': sys.exit(main())
