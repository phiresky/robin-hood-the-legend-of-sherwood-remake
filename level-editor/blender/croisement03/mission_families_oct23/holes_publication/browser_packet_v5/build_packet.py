"""Build config.json + manifest.json of the FROZEN, UNSEALED normal-editor packet for the C3 leaf-covered hole publication
(plan ../plan.json). v8 conventions: admit.py (all four shared FIFO slots + browser.lock, --verify-only / --root-approved-run),
seal-runtime.py (root seals app/shared source membership after install), vite.nowatch.config.mjs, the 3 Chromium
anti-throttling flags, editor mounted in div#root.app.editor-app with the bounded-canvas assertion, selects re-queried,
reload re-reads window.reviewViewport. expected_install = the plan's target hashes, so a real run refuses until installed.
python3 build_packet.py   (writes only inside this packet; no browser is launched)"""
from pathlib import Path
import hashlib, json
P = Path(__file__).resolve().parent; PUB = P.parent; ROOT = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood'); LIB = ROOT / 'level-editor/library'
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest(); load = lambda p: json.loads(Path(p).read_text())
assert not (P / 'browser-result').exists()
plan = load(PUB / 'plan.json'); after = {r['target']: r['new_sha256'] for r in plan['records']}
MAP = LIB / 'scenes/croisement03.rhlos-map.json'; INDEX = LIB / 'mission-states/index.json'
st = load(PUB / 'stage/contracts.json'); rows = []
CLOSE_SITES = {f'hole-{i:02d}' for i in range(8)}; close_ids = []
for r in st['families']['holes']['index_rows_proposed']:
    c = load(PUB / 'stage/library' / r['contract']['path']); fam = c['families'][0]; pid = fam['patch_ids'][0]
    ps = next(p for p in c['native']['patch_states'] if p['id'] == pid)
    b = lambda ph: dict(model=fam['physical'][ph][0]['model'], model_sha256=fam['physical'][ph][0]['model_sha256'])
    row = dict(id=r['id'], mission=r['mission'], site=r['site'], slug=(r['mission'] + '-' + pid.split('-')[-1]).lower().replace('_', '-'), contract=r['contract'],
               frames=[dict(path=f['path'], sha256=f['sha256']) for f in ps['initial']], initial=b('initial'), applied=b('applied'),
               expect_x=fam['physical']['initial'][0]['position'], aperture=r['aperture'])
    ap = load(PUB / 'stage/library' / r['aperture']['path']); rc = ap['receivers'][0]['replacement']; row['receiver'] = dict(model=rc['model'], model_sha256=rc['model_sha256'])
    # cap footprint on the ground plane (three world, glTF y-up): the sealed-well box = cap box + 0.5 units, from the v4 cut report
    import math; S = math.sin(math.radians(35)); bx0, by0, bw, bh = load(PUB.parent / 'holes/aperture-v4/apertures-report.json')['box_local']
    sx, sy = next(s for s in ap['sites'] if s['id'] == r['site'])['endpoint_position'][0], next(s for s in ap['sites'] if s['id'] == r['site'])['endpoint_position'][2] * S
    row['footprint'] = [sx + bx0 - .5, (sy + by0 - .5) / S, sx + bx0 + bw + .5, (sy + by0 + bh + .5) / S]
    rows.append(row)
for site in sorted(CLOSE_SITES): close_ids.append(next(x['id'] for x in rows if x['site'] == site))

config = dict(library=str(LIB), map_sha256=sha(MAP), index_sha256='SET_AT_SEAL', rows=rows, closeups=close_ids, initial_nodes=1, applied_nodes=1,
              closeup=dict(views=['game (0 deg)', 'orbit 90', 'orbit 180', 'orbit 270'], elevation_deg=35, states=['art (game)', '3D initial', '3D final']))
(P / 'config.json').write_text(json.dumps(config, indent=2) + '\n')
expected = {str(MAP): sha(MAP)}  # the shared index is verified by row and pinned at seal time
for x in rows:
    expected[str(LIB / x['contract']['path'])] = x['contract']['sha256']
    for k in ('initial', 'applied', 'receiver'): expected[str(LIB / x[k]['model'])] = x[k]['model_sha256']
    expected[str(LIB / x['aperture']['path'])] = x['aperture']['sha256']
    for f in x['frames']: expected[str(LIB / f['path'])] = f['sha256']
for t, h in expected.items(): assert t == str(MAP) or after.get(t) == h or (Path(t).is_relative_to(LIB / 'mission-states/croisement03/resources')), t
pins = {}
for name in ['index.html', 'editor.tsx', 'observe-library.js', 'check.js', 'reload-check.js', 'run.mjs', 'admit.py', 'protocol.py', 'seal-runtime.py', 'shared_index_rows.py', 'vite.nowatch.config.mjs', 'config.json', 'build_packet.py']:
    pins[str(P / name)] = sha(P / name)
pins[str(PUB / 'plan.json')] = sha(PUB / 'plan.json')
manifest = {'status': 'PREPARED_UNSEALED_NOT_LAUNCHED', 'supersedes': dict(packets=[str(PUB / 'browser-packet-v1'), str(PUB / 'browser-packet-v2'), str(PUB / 'browser-packet-v3'), str(PUB / 'browser-packet-v4')], v4_failure='hole-00 orbit225/315, hole-07 orbit45/315/high315: 1-3 px each, all from criterion (b) magenta-on-owned; every counted ray crossed the ground plane OFF the map (x -0.6..-0.8 / z 1674.2..1674.5 > 1673.7) on the terrain edge line, far from the pit (analysis/hole-probe-v4-counted-pixels.png)', v5_fix='(b) requires 3x3 interior first-hit ownership (York v8) and a ground crossing inside the map rectangle; off-map magenta is reported separately', v4_change='views where the pit/well owns < 50 px are NOT_OBSERVABLE (recorded, not failed); per site the game camera + >= 5 observed views with 0 see-through are required; 10 extra probe views (65 deg x 8 azimuths, 82 deg x 2) so canopy-covered sites stay provable', v2_failure='hole-emb03-foc-mp-006-applied-orbit135-probe: see_through_px 52 (root review: pit covered by a tree canopy; magenta = off-map void through gaps between leaf cards)', v3_fix='count magenta only where the camera ray crosses the cap footprint on the ground plane or falls on a pit/well first-hit owner pixel (York v8 flat-mask technique)', v1=dict(packet=str(PUB / 'browser-packet-v1'), failure='No see-through hole-emb02-foc-mk-007-applied-orbit45: sentinel_px 950, window_px 42496', diagnosis='probe artefact, not installed content: v1 re-rendered the scene offscreen with v.camera outside the editor loop (which renders with activeCamera() after its own per-frame updates); the editor screenshot of the same view shows terrain and pit with no background pixels in that rectangle (17 near-background-colour texels, all dark leaf texels). All aperture/endpoint materials are double-sided, so culling cannot open a gap.', fix='probe the editor real frame: magenta scene background through the editor loop, screenshot, count enclosed magenta components in the projected pit rectangle (run.mjs)')), 'root': str(ROOT), 'library': str(LIB), 'pool': str(ROOT / 'level-editor/work/needs-review/lincoln-refinement/render-slots'),
            'port': 5880, 'profile_parent': str(ROOT / '.cache'), 'plan': str(PUB / 'plan.json'), 'plan_sha256': sha(PUB / 'plan.json'), 'pins': pins, 'expected_install': expected,
            'chromium_flags': ['--disable-background-timer-throttling', '--disable-renderer-backgrounding', '--disable-backgrounding-occluded-windows'],
            'vite_config': str(P / 'vite.nowatch.config.mjs'), 'cdp_evaluate_timeout_ms': 120000, 'stage_budget_seconds': 900, 'inner_wait_seconds': 600,
            'modeled_on': ['level-editor/work/active/croisement02/net01-completion-oct22-v4/browser-packet-closeup-v1 (flow, passed 91 checks)',
                           '.worktrees/york-five-approved-stage-oct20/level-editor/work/active/york/fog-completion-oct22-v1/fog-runtime-patch-v1/browser-packet-v8 (admit/seal/protocol)'],
            'scope': (f'Normal editor, Crossings03: for each of 6 missions, import via the Mission picker; for each of its {len(rows)} hole rows select the State preview row, '
                      'show Original artwork, 3D initial and 3D final with every fetched index/contract/endpoint/receiver/aperture/frame byte checked against the published pins; '
                      f'close-ups at all 8 sites ({len(close_ids)} rows) in the game camera and 7 orbit views (35 deg) plus, for the revealed state, 10 probe views (65 deg x 8, 82 deg x 2); '
                      'see-through counted only through the cap footprint or on pit/well first-hit pixels of the real editor frame; views with < 50 owned px are NOT_OBSERVABLE; per site the game camera + >= 5 observed views must be sealed; save; full reload and re-show.'),
            'run_order': ['root: python3 ../execute_transaction.py --apply --root-reviewed --readers-quiescent', 'root: python3 seal-runtime.py . --root-reviewed', 'python3 admit.py --verify-only', 'root: python3 admit.py --root-approved-run'],
            'limits': ['Screenshots require root visual review; no approval is inferred.', 'Save writes only the disposable browser profile (OPFS).'],
            'environment_note': 'Chromium under the srt sandbox needs allowAllUnixSockets and a short TMPDIR.', 'runtime_sealed': False}
(P / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
print(json.dumps({'config_sha256': sha(P / 'config.json'), 'manifest_sha256': sha(P / 'manifest.json'), 'pins': len(pins), 'expected_install': len(expected), 'rows': len(rows), 'closeups': close_ids}))
