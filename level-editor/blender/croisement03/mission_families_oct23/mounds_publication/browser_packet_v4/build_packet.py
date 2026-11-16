"""Build config.json + manifest.json of the FROZEN, UNSEALED normal-editor packet for the C3 hiding-mound publication
(plan ../plan.json). v8 conventions: admit.py (all four shared FIFO slots + browser.lock, --verify-only / --root-approved-run),
seal-runtime.py (root seals app/shared source membership after install), vite.nowatch.config.mjs, the 3 Chromium
anti-throttling flags, editor mounted in div#root.app.editor-app with the bounded-canvas assertion, selects re-queried,
reload re-reads window.reviewViewport. expected_install = the plan's target hashes, so a real run refuses until installed.
python3 build_packet.py   (writes only inside this packet; no browser is launched)"""
from pathlib import Path
import hashlib, json, sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools')); import glbio, numpy as np
P = Path(__file__).resolve().parent; PUB = P.parent; ROOT = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood'); LIB = ROOT / 'level-editor/library'
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest(); load = lambda p: json.loads(Path(p).read_text())
assert not (P / 'browser-result').exists()
plan = load(PUB / 'plan.json'); after = {r['target']: r['new_sha256'] for r in plan['records']}
MAP = LIB / 'scenes/croisement03.rhlos-map.json'; INDEX = LIB / 'mission-states/index.json'
def local_center(p):
    d, bb = glbio.load(p); P = np.concatenate([t[3].reshape(-1, 3) for t in glbio.triangles(d, bb, 0)]); return (P.min(0) + P.max(0)) / 2
st = load(PUB / 'stage/contracts.json'); rows = []
CLOSE_SITES = {'mound-05', 'mound-16', 'mound-21'}; close_ids = []
for r in st['families']['mounds']['index_rows_proposed']:
    c = load(PUB / 'stage/library' / r['contract']['path']); fam = c['families'][0]; pid = fam['patch_ids'][0]
    ps = next(p for p in c['native']['patch_states'] if p['id'] == pid)
    b = lambda ph: dict(model=fam['physical'][ph][0]['model'], model_sha256=fam['physical'][ph][0]['model_sha256'])
    row = dict(id=r['id'], mission=r['mission'], site=r['site'], slug=(r['mission'] + '-' + pid.split('-')[-1]).lower().replace('_', '-'), contract=r['contract'],
               frames=[dict(path=f['path'], sha256=f['sha256']) for f in ps['initial']], initial=b('initial'), applied=b('applied'),
               expect_x=fam['physical']['initial'][0]['position'][0],
               # v4: the framed box centre = contract position + the endpoint model's own local bbox centre (glTF y-up),
               # computed from the installed model bytes (v3 compared the centre with the bare display x, 116 units off).
               expect_center={ph: [float(v) for v in (np.array(fam['physical'][ph][0]['position']) + local_center(LIB / fam['physical'][ph][0]['model']))] for ph in ('initial', 'applied')})
    rows.append(row)
for site in sorted(CLOSE_SITES): close_ids.append(next(x['id'] for x in rows if x['site'] == site))
close_ids.append(next(x['id'] for x in rows if x['mission'] == 'Tac17_FoC_EC'))  # one row from the cropped Tac17 native block
config = dict(library=str(LIB), map_sha256=sha(MAP), index_sha256='SET_AT_SEAL', rows=rows, closeups=close_ids, initial_nodes=67, applied_nodes=1,
              closeup=dict(views=['game (0 deg)', 'orbit 90', 'orbit 180', 'orbit 270'], elevation_deg=35, states=['art (game)', '3D initial', '3D final']))
(P / 'config.json').write_text(json.dumps(config, indent=2) + '\n')
expected = {str(MAP): sha(MAP)}  # the shared index is verified by row and pinned at seal time
for x in rows:
    expected[str(LIB / x['contract']['path'])] = x['contract']['sha256']
    for k in ('initial', 'applied'): expected[str(LIB / x[k]['model'])] = x[k]['model_sha256']
    for f in x['frames']: expected[str(LIB / f['path'])] = f['sha256']
for t, h in expected.items(): assert t == str(MAP) or after.get(t) == h or (Path(t).is_relative_to(LIB / 'mission-states/croisement03/resources')), t
pins = {}
for name in ['index.html', 'editor.tsx', 'observe-library.js', 'check.js', 'reload-check.js', 'run.mjs', 'admit.py', 'protocol.py', 'seal-runtime.py', 'shared_index_rows.py', 'vite.nowatch.config.mjs', 'config.json', 'build_packet.py']:
    pins[str(P / name)] = sha(P / name)
pins[str(PUB / 'plan.json')] = sha(PUB / 'plan.json')
manifest = {'status': 'PREPARED_UNSEALED_NOT_LAUNCHED', 'supersedes': dict(packets=[str(PUB / 'browser-packet-v1'), str(PUB / 'browser-packet-v2'), str(PUB / 'browser-packet-v3')], v3_failure='Mound framed at its site mound-tac17-foc-ec-009-initial: found 67, center [94, 3.2, 1439.8], expect -22', v3_diagnosis='data correct: the installed Tac17 row sits at display x -22 and the initial model local bbox centre is x +116 (z +243.79), so the framed centre 94 / 1439.8 is exactly right; v3 compared against the bare display x with an 80-unit tolerance', v4_fix='expected centre = contract position + local bbox centre of the installed model, tolerance 2 units in x and z', v2_refusal='seal-runtime pinned the whole post-install shared index; another map appended 17 rows', v3_fix='rows verified by id/entry/contract sha; index bytes pinned at seal time', v1_failure_detail=dict(packet=str(PUB / 'browser-packet-v1'), failure='Timeout (600s wait) mound nodes in scene for mound-tac17-foc-ec-009-initial', diagnosis='check.js matched glTF node names on Mesh objects only; the 67 initial leaf-clump nodes have 3 primitives each and load as Groups whose child Meshes carry mesh-definition names, so 0 matched. The initial endpoint is present (the earlier "No object is present" hint checks passed and the contract binds the installed initial model). Fix: match on the mesh or any ancestor and assert 67 initial / 1 applied nodes.')), 'root': str(ROOT), 'library': str(LIB), 'pool': str(ROOT / 'level-editor/work/needs-review/lincoln-refinement/render-slots'),
            'port': 5876, 'profile_parent': str(ROOT / '.cache'), 'plan': str(PUB / 'plan.json'), 'plan_sha256': sha(PUB / 'plan.json'), 'pins': pins, 'expected_install': expected,
            'chromium_flags': ['--disable-background-timer-throttling', '--disable-renderer-backgrounding', '--disable-backgrounding-occluded-windows'],
            'vite_config': str(P / 'vite.nowatch.config.mjs'), 'cdp_evaluate_timeout_ms': 120000, 'stage_budget_seconds': 900, 'inner_wait_seconds': 600,
            'modeled_on': ['level-editor/work/active/croisement02/net01-completion-oct22-v4/browser-packet-closeup-v1 (flow, passed 91 checks)',
                           '.worktrees/york-five-approved-stage-oct20/level-editor/work/active/york/fog-completion-oct22-v1/fog-runtime-patch-v1/browser-packet-v8 (admit/seal/protocol)'],
            'scope': (f'Normal editor, Crossings03: for each of 6 missions, import via the Mission picker; for each of its {len(rows)} mound rows select the State preview row, '
                      'show Original artwork, 3D initial and 3D final with every fetched index/contract/model/frame byte checked against the published pins; close-ups '
                      f'(game camera + orbit 90/180/270) of {len(close_ids)} rows incl. one Tac17 row (cropped native block); save to the disposable profile; full reload and re-show.'),
            'run_order': ['root: python3 ../execute_transaction.py --apply --root-reviewed --readers-quiescent', 'root: python3 seal-runtime.py . --root-reviewed', 'python3 admit.py --verify-only', 'root: python3 admit.py --root-approved-run'],
            'limits': ['Screenshots require root visual review; no approval is inferred.', 'Save writes only the disposable browser profile (OPFS).'],
            'environment_note': 'Chromium under the srt sandbox needs allowAllUnixSockets and a short TMPDIR.', 'runtime_sealed': False}
(P / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
print(json.dumps({'config_sha256': sha(P / 'config.json'), 'manifest_sha256': sha(P / 'manifest.json'), 'pins': len(pins), 'expected_install': len(expected), 'rows': len(rows), 'closeups': close_ids}))
