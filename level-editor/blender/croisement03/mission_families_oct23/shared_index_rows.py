"""Install verification for publications that append to SHARED files (every map's publications append rows to
library/mission-states/index.json; bundles append to work/final/<map>/retention.json). A record of kind
mission_state_index is verified by ROW: every id in plan['index_rows_added'] must be present exactly once in the live
index with an entry identical to the staged one, and its contract file must match the pinned sha. A record of kind
final_retention_index is verified by containment of our update key and file records. Every other record must match
byte-for-byte. Used by admit.py and seal-runtime.py (pinned in the packet manifest)."""
import hashlib, json
from pathlib import Path
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()


def verify_installed(plan, update_key):
    lib = Path(plan['library'])
    for row in plan['records']:
        t = Path(row['target'])
        if row['kind'] == 'final_retention_index':
            staged, live = json.loads(Path(row['source']).read_text()), json.loads(t.read_text()); have = {(f['path'], f['sha256']) for f in live['files']}
            assert live.get(update_key) == staged[update_key] and all((f['path'], f['sha256']) in have for f in staged['files'] if f['path'].startswith(staged[update_key]['bundle'] + '/')), 'Retention records missing from ' + str(t)
            continue
        if row['kind'] == 'mission_state_index':
            staged = {e['id']: e for e in json.loads(Path(row['source']).read_text())['entries']}; live = json.loads(t.read_text())['entries']
            for rid in plan['index_rows_added']:
                rows = [e for e in live if e['id'] == rid]
                assert len(rows) == 1 and rows[0] == staged[rid], 'Index row missing or changed: ' + rid
                assert sha(lib / rows[0]['contract']['path']) == rows[0]['contract']['sha256'], 'Contract changed: ' + rid
            ids = [e['id'] for e in live]; assert len(ids) == len(set(ids)), 'Duplicate index ids'
            continue
        assert t.is_file() and sha(t) == row['new_sha256'], 'Publication must be installed first: ' + row['target']
    return sha(lib / 'mission-states/index.json')
