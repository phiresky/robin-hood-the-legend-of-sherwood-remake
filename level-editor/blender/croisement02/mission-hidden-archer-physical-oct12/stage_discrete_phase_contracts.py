"""Stage additive private contracts for ten approved discrete archer occurrences."""
import hashlib
import json
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
BASE = ROOT / 'level-editor/work/active/croisement02'
INPUT = BASE / 'mission-hidden-archer-physical-oct12-v1/approved03-04-textures-v1/private-phase-integration-v1'
OUT = BASE / 'archer03-04-discrete-delivery-v3'
LIB = ROOT / 'level-editor/library'

def read(p): return json.loads(p.read_text())
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def pin(p): return {'path': str(p), 'sha256': sha(p)}
def save(p, value):
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open('x') as f: json.dump(value, f, indent=2); f.write('\n')

def main():
    assert not OUT.exists()
    snapshot = read(BASE / 'archer-root-input-snapshot-oct13.json')
    for relative, expected in snapshot['pins'].items(): assert sha(ROOT / relative) == expected, relative
    delta = read(INPUT / 'mission-contract-delta-v2.json')
    catalog = read(LIB / 'mission-states/index.json')
    coupling = read(BASE / 'mission-coupling-oct12-v1/bindings-v2.json')
    assert len(delta['occurrences']) == 10
    resources, models, rows, additions = {}, {}, [], []
    def visit(value):
        if isinstance(value, dict):
            if 'path' in value and 'sha256' in value:
                path = LIB / value['path']; assert sha(path) == value['sha256'], path
                row = {'path': str(path), 'sha256': value['sha256']}
                assert value['path'] not in resources or resources[value['path']] == row
                resources[value['path']] = row
            for item in value.values(): visit(item)
        elif isinstance(value, list):
            for item in value: visit(item)
    for occurrence in delta['occurrences']:
        profile = occurrence['profile']; number = profile[-2:]; mission = occurrence['mission']
        candidates = [e for e in catalog['entries'] if e['mission'] == mission and any(p['profile']['name'] == profile for p in read(LIB/e['contract']['path'])['native'].get('patch_states',[]))]
        candidates.sort(key=lambda e: len(read(LIB/e['contract']['path'])['native'].get('patch_states',[])), reverse=True)
        assert candidates, mission
        template = candidates[0]; source_path = LIB / template['contract']['path']
        assert sha(source_path) == template['contract']['sha256']
        source = read(source_path); native = deepcopy(source['native'])
        patch = next(p for p in native['patch_states'] if p['source']['index'] == occurrence['patch_index'])
        assert patch['profile']['name'] == profile
        assert patch['activation'] == 'initial-only'
        patch['activation'] = 'phases'
        assert patch['integrate_in_background'] and patch['definitive'] and not patch['final']
        assert len(patch['initial']) == 1 and len(patch['transition']) == 3
        assert all(f['delay'] == 1 for f in patch['initial'] + patch['transition'])
        mission_pin = template['mission_data']; mission_path = LIB / mission_pin['path']
        assert sha(mission_path) == mission_pin['sha256']
        raw = read(mission_path)['mission_patches'][occurrence['patch_index']]
        coupled = next(r for r in coupling['rows'] if r['mission'] == mission and r['patch_index'] == occurrence['patch_index'])
        assert raw == coupled['patch']
        assert occurrence['retained_trigger'] == coupled['trigger']
        physical = {}
        for mapping, native_frame in zip(occurrence['phase_mapping'], patch['initial'] + patch['transition']):
            phase = mapping['phase']; model = INPUT / 'exports-v1' / f'{number}-{phase}.glb'
            assert sha(model) == mapping['private_glb']['sha256']
            sf = mapping['source_frame']
            assert sf['size'] == [native_frame['width'], native_frame['height']]
            assert sf['top_left'] == [p+o for p,o in zip(patch['display_position'],native_frame['offset'])]
            logical = f'mission-states/croisement02/private-archer03-04-v1/models/{number}-{phase}.glb'
            models[logical] = pin(model)
            physical[phase] = [{'id': f'archer{number}-{phase}', 'role': 'objects', 'model': logical,
                'model_sha256': sha(model), 'resources': [], 'position': [0,0,0]}]
        family = {'id': f'archer{number}-{mission}', 'element_ids': [], 'background_ids': [],
            'patch_ids': [patch['id']], 'body_terminal_tick': 5,
            'physical': {'initial': physical['initial'], 'applied': physical['applied'], 'motion': {
                'kind': 'native-patch-model-frames', 'patch_id': patch['id'],
                'source_motion_sha256': sha(INPUT / 'mission-contract-delta-v2.json'),
                'model_frames': [physical['transition-0'], physical['transition-1'], deepcopy(physical['applied'])]}}}
        contract = {'version':1, 'scope':'controlled-state-preview','native':native,'families':[family]}
        path = OUT / 'contracts' / f'{family["id"]}.json'; save(path,contract); visit(native)
        entry = {**deepcopy(template), 'id': f'private-{family["id"]}', 'name': f'Hidden archer {number} discrete motion',
            'contract': {'path': f'mission-states/croisement02/private-archer03-04-v1/contracts/{family["id"]}.json','sha256':sha(path)}}
        entry.pop('aperture',None); entry.pop('kind',None)
        assert not any(e['id'] == entry['id'] for e in catalog['entries'])
        additions.append(entry)
        rows.append({'id':patch['id'],'family_id':family['id'],'mission':mission,'profile':number,
            'source_contract':pin(source_path),'contract':pin(path), 'entry':entry,
            'native_change':{'patch_id':patch['id'],'field':'activation','before':'initial-only','after':'phases'},
            'mission_source':{'name':mission,'data':pin(mission_path),'level':pin(LIB/template['level_data']['path']),
                'camera':{'kind':'oblique-orthographic','elevation_deg':35}},
            'retained_trigger':occurrence['retained_trigger'],'runtime_patch_index':occurrence['runtime_patch_index']})
    save(OUT/'catalog-additions.json',{'base_catalog':pin(LIB/'mission-states/index.json'),
        'preserved_existing_entries':len(catalog['entries']),'additions':additions,'replace_whole_index':False})
    save(OUT/'reader-config.json',{'status':'PRIVATE_CPU_AND_BROWSER_PENDING','bindings':rows,
        'models':models,'native_resources':resources,'phase_delta':pin(INPUT/'mission-contract-delta-v2.json'),
        'approval_delta':pin(INPUT/'phase-integration-delta.json'),
        'saved_appearance_review':pin(INPUT/'browser-packet-v2/root-review-v1.json'),
        'catalog_delta':pin(OUT/'catalog-additions.json'),'canonical_writes':False,
        'limits':['Private model timeline; gameplay actor triggering and full scene receiver context remain separate.',
                  'All models retain saved world placement. No static replacement or aperture authority invented.']})
    print(json.dumps({'out':str(OUT),'occurrences':len(rows),'models':len(models),'native_resources':len(resources)}))
if __name__ == '__main__': main()
