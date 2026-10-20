"""Pin prospective scene consumption without claiming unavailable binary verification."""
from pathlib import Path
import json,hashlib
L=Path('work/active/york/tree42-worker-resume-v1');O=L/'eight-house-browser-packet-oct20-v1';O.mkdir(exist_ok=True)
C=L/'canonical-scope-input-oct19-v1/level-editor/library';I=L/'approval-status-root-input-oct19-v1';S=L/'eight-house-integration-scope-oct20-v1'
load=lambda p:json.loads(p.read_text())
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
proposal=S/'proposed-york.rhlos-map.json';doc=load(proposal);scope=load(S/'scope.json');changed={r['asset_id']:r for r in scope['assets']};files=[];missing=[]
for ref in doc['sceneAssets']+doc['assetSources']:
    aid=ref['id'];writes={Path(w['destination']).name:w for w in changed.get(aid,{}).get('writes_after_required_checks',[])}
    descriptor=I/writes['asset.json']['source'] if writes else C/ref['descriptor']
    assert sha(descriptor)==ref['descriptor_sha256'],aid
    desc=load(descriptor)
    for key in ['model','descriptor']:
        basename=Path(ref[key]).name
        actual=I/writes[basename]['source'] if basename in writes else C/ref[key]
        row={'asset_id':aid,'library_path':ref[key],'sha256':ref[key+'_sha256'],'candidate':aid in changed,'available_path':str(actual) if actual.is_file() else None,'verified_bytes':False}
        if actual.is_file():assert sha(actual)==row['sha256'];row['verified_bytes']=True
        else:missing.append(ref[key])
        files.append(row)
    for resource in desc.get('resources',[]):
        files.append({'asset_id':aid,'library_path':resource['path'],'sha256':resource.get('sha256'),'candidate':aid in changed,'verified_bytes':False,'role':'descriptor-resource'})
    for name,w in writes.items():
        if name in ['asset.json','model.glb']:continue
        actual=I/w['source'];exists=actual.is_file()
        if exists:assert sha(actual)==w['source_sha256']
        files.append({'asset_id':aid,'library_path':str(Path(w['destination']).relative_to('level-editor/library')),'sha256':w['source_sha256'],'candidate':True,'available_path':str(actual) if exists else None,'verified_bytes':exists,'role':'derivative-or-receipt'})
        if not exists:missing.append(w['source'])
runtime=[]
for base in ['level-editor/app/src','level-editor/shared/src','level-editor/refinement/browser']:
    for p in sorted(Path(base).rglob('*')):
        if p.is_file() and p.suffix in ['.ts','.tsx','.js','.mjs','.mts','.css','.html','.sh']:runtime.append({'path':str(p),'sha256':sha(p)})
for name in ['level-editor/app/package.json','level-editor/shared/package.json','pnpm-lock.yaml','package.json','level-editor/refinement/prepare_publication_browser.py','level-editor/refinement/scene_manifest.py','level-editor/refinement/stored_map.py','level-editor/refinement/asset_index.py']:
    p=Path(name)
    if p.is_file():runtime.append({'path':str(p),'sha256':sha(p)})
for name,data in [('scene-consumption.json',files),('runtime-candidate-pins.json',runtime)]: (O/name).write_text(json.dumps(data,indent=2)+'\n')
report={'status':'INPUT_CONTRACT_ONLY_BINARY_AND_BROWSER_PENDING','source_scene_sha256':scope['scene_sha256'],'candidate_scene_path':str(proposal),'candidate_scene_sha256':sha(proposal),'scene_consumption_sha256':sha(O/'scene-consumption.json'),'runtime_candidate_manifest_sha256':sha(O/'runtime-candidate-pins.json'),'runtime_scope':'Worktree candidate runtime files; not evidence of a launched or consumed browser runtime. Dependency closure must be frozen by root admission.','candidate_assets':sorted(changed),'scene_asset_count':len(doc['assetSources'])+len(doc['sceneAssets']),'placement_count':len(doc['placements']),'missing_binary_paths':missing,'protected_context':'All non-eight-house asset pins and every placement/state binding unchanged from pinned source document.','browser_launched':False,'canonical_writes':False,'next':['Root stages exact missing binaries and current runtime dependency closure.','Verify GLB embedded resource/accessor/extension/node structure and all derivative receipts.','Generate private index from mixed current context plus eight candidates.','Run production editor functional audit through normal shared admission; root owns launch and image review.','Guard against live scene or source drift immediately before publication.']}
(O/'packet-status.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({'scene_assets':report['scene_asset_count'],'placements':report['placement_count'],'files':len(files),'runtime_files':len(runtime),'missing':len(missing)}))
