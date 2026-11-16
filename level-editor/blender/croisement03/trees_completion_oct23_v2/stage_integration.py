"""Private Tree02-09 integration candidate (owner mapping + crown policy W). Never writes the library.

Generalizes restart2_stage_tree25_cluster.py: each wood-only export gets its parity-proposal descriptor,
the library staging pipeline (unify_map_assets.stage -> hybrid_library.stage_hybrid) produces canonical
asset bytes, and a private croisement03 map retires the 13 baseline groups (006-011,013-019; 012 kept)
and places the 8 tree assets at their parity transforms. Untouched placements must be byte-equal.
python3 -I stage_integration.py   (run under prlimit --as=8589934592)
"""
import copy, hashlib, json, shutil, sys
from pathlib import Path
ROOT = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood')
sys.path.insert(0, str(ROOT / 'level-editor/refinement'))
from asset_index import write_asset_index
from unify_map_assets import stage
from hybrid_library import stage_hybrid
V2 = Path(__file__).resolve().parents[1]
PAR = V2 / 'integration' / (sys.argv[1] if len(sys.argv) > 1 else 'parity'); OUT = V2 / 'integration' / (sys.argv[2] if len(sys.argv) > 2 else 'stage-v1')
APPROVAL = V2.parent / 'trees-completion-oct22-v1/gallery/user-approval-oct23-v1.json'


def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def read(p): return json.loads(Path(p).read_text())
def write(p, v): Path(p).parent.mkdir(parents=True, exist_ok=True); Path(p).write_text(json.dumps(v, indent=2) + '\n')


def main():
    assert shutil.disk_usage(ROOT).free > 25 * 1024**3; OUT.mkdir(parents=True, exist_ok=False)
    ap = read(APPROVAL); assert sha(APPROVAL) == 'c9adaa04c4275c86a4af08473e2aa488800574bc1237717531b48ff1fe8702aa'
    for cid, opt in [('croisement03-trees02-09-crown-policy', 'W'), ('croisement03-trees02-09-owner-mapping', None)]:
        c = next(x for x in ap['cards'] if x['id'] == cid); assert c['decision'] == 'APPROVED' and (opt is None or c['option'] == opt)
    live = ROOT / 'level-editor/library'; map_path = live / 'scenes/croisement03.rhlos-map.json'
    receipt = read(PAR / 'receipt.json'); assert sha(map_path) == receipt['live_map_sha256'], 'live map advanced; re-run parity'
    document = read(map_path); before = copy.deepcopy(document); guards = {str(map_path): sha(map_path)}; reports = {}; retired = set()
    ids = [f'croisement03-tree-{t:02}' for t in range(2, 10)]
    for identity in ids:
        report = read(PAR / identity / 'parity.json'); reports[identity] = report; guards.update(report['protectedFiles'])
        retired.update(f['prior_asset'] for f in report['fragments'])
        exp_name = sys.argv[3] if len(sys.argv) > 3 else 'export-v1'; export = V2 / 'trees' / f'tree{identity[-2:]}' / exp_name; dest = OUT / 'input/3d-assets' / identity
        if exp_name == 'export-v1':
            proof = read(export / 'export-proof.json')
            for rel, digest in proof['files'].items(): assert sha(export / rel) == digest
            shutil.copytree(export / 'assets' / identity, dest)
        else:  # trio recipe: layered export_editor model + parity-proposal descriptor
            report = read(export / 'report.json'); assert sha(export / 'model.glb') == report['model_sha256'] and all(report['images_exact'].values())
            dest.mkdir(parents=True); shutil.copy2(export / 'model.glb', dest / 'model.glb')
        write(dest / 'asset.json', read(PAR / identity / 'asset-metadata-proposal.json'))
    assert 'croisement03-group-012' not in retired and len(retired) == 13
    (OUT / 'input/scenes').mkdir(); write_asset_index(OUT / 'input/3d-assets')
    stage(OUT / 'input', OUT / 'canonical/library'); stage_hybrid(OUT / 'canonical/library', OUT / 'map-assets')
    index = read(OUT / 'map-assets/3d-assets/index.json'); assert {a['id'] for a in index['assets']} == set(ids)
    document['assetSources'] = [r for r in document['assetSources'] if r['id'] not in retired]
    document['placements'] = [p for p in document['placements'] if not (set(p['assets']) & retired)]
    for entry in sorted(index['assets'], key=lambda e: e['id']):
        identity = entry['id']; path = OUT / 'map-assets/3d-assets' / entry['descriptor']; descriptor = read(path)
        proposal = read(PAR / identity / 'asset-metadata-proposal.json'); assert descriptor['gameplay'] == proposal['gameplay'] and descriptor['parts'] == proposal['parts']
        document['assetSources'].append(dict(id=identity, descriptor='3d-assets/' + entry['descriptor'], descriptor_sha256=sha(path), model='3d-assets/' + entry['model'],
                                             model_sha256=sha(OUT / 'map-assets/3d-assets' / entry['model']), model_scene=descriptor['model_scene']))
        document['placements'].append(dict(id=identity, assets=[identity], transform=reports[identity]['proposed_transform']))
    assert [p for p in document['placements'] if not set(p['assets']) & set(ids)] == [p for p in before['placements'] if not set(p['assets']) & retired]
    for p, digest in guards.items(): assert sha(Path(p)) == digest
    write(OUT / 'croisement03.rhlos-map.json', document)
    write(OUT / 'receipt.json', dict(status='PRIVATE_INTEGRATION_CANDIDATE; appearance approval pending; no library plan', assets=ids, retired_native_assets=sorted(retired),
        kept=['croisement03-group-012'], crown_policy='W (wood only)', live_guards=guards, parity_receipt=str(PAR / 'receipt.json'), parity_receipt_sha256=sha(PAR / 'receipt.json'),
        untouched_placements_preserved=True, live_library_changed=False))
    print(OUT, len(retired))


if __name__ == '__main__':
    main()
