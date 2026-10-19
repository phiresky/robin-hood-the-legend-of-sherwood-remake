"""Prepare exact eight-house integration scope from frozen stage and current metadata."""
from pathlib import Path
import json,hashlib
L=Path('work/active/york/tree42-worker-resume-v1');I=L/'approval-status-root-input-oct19-v1';C=L/'canonical-scope-input-oct19-v1';O=L/'eight-house-integration-scope-oct20-v1';O.mkdir(exist_ok=True)
load=lambda p:json.loads(p.read_text());sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
for base in [I,C]:
 for row in load(base/'transfer.json'):assert sha(base/row['path'])==row['sha256']
scene=load(C/'level-editor/library/scenes/york.rhlos-map.json');refs={a['id']:a for a in scene['assetSources']};pins=load(next(I.rglob('publication-pins-v2.json')));handoff=load(next(I.rglob('handoff-v2.json')));records={r['asset']:r for r in handoff['records']};rows=[]
for r in pins['assets']:
 aid=r['asset'];current=refs[aid];before=r['canonical_before'];assert len(before)==2
 assert before['level-editor/library/'+current['descriptor']]==current['descriptor_sha256'];assert before['level-editor/library/'+current['model']]==current['model_sha256']
 staged={Path(p).name:{'path':p,'sha256':h}for p,h in r['staged'].items()};assert staged['model.glb']['sha256']==records[aid]['staged_model_sha256'];old=load(C/'level-editor/library'/current['descriptor']);new=load(I/staged['asset.json']['path'])
 for field in ['id','gameplay','source_origin_scene']:assert old[field]==new[field],(aid,field)
 normalized_parts=[{k:v for k,v in part.items()if k!='default_hidden' or v is not False}for part in new['parts']];assert normalized_parts==old['parts'],(aid,'parts apart from explicit default_hidden false')
 writes=[{'source':v['path'],'source_sha256':v['sha256'],'destination':str(Path('level-editor/library')/Path(current['model']).parent/k)}for k,v in staged.items()]
 rows.append({'asset_id':aid,'canonical_before':before,'canonical_still_matches_pre_stage':True,'exact_staged_model_current':current['model_sha256']==staged['model.glb']['sha256'],'writes_after_required_checks':writes,'approved_worker_sha256':records[aid]['approved_worker_sha256'],'source_origin_parts_gameplay_unchanged':True,'part_metadata_change':'Explicit default_hidden:false added; otherwise parts exact'})
assert len(rows)==8
report={'status':'EIGHT_HOUSE_SCOPE_RECONCILED_NOT_AUTHORIZED_PUBLICATION','scene_sha256':sha(C/'level-editor/library/scenes/york.rhlos-map.json'),'assets':rows,'per_asset_file_writes':sum(len(r['writes_after_required_checks'])for r in rows),'current_assets_protected':sorted(set(refs)-{r['asset_id']for r in rows}),'shared_writes':'Rebuild index and update only eight assetSources pins in current map; preserve all other map fields/placements. Do not install old full snapshot.','required_before_publish':['Bind seven original final appearance approval receipts and eighth next28 receipt to exact staged worker/model chain.','Verify current stage binary files and retained reproduction/source/raw generation artifacts.','Rebase current map/market assembly context into browser packet; root runs browser and reviews actual images.','Refresh final retention with exact approved editable models and synthesis provenance.','Recheck canonical before hashes under publication lock.'],'context_drift':'Earlier browser failed before launch due pottery-stall semantic changes; current scene uses market-state assembly and remainder assets. Old browser config is not reusable.','new_browser_launched':False,'canonical_writes':False}
(O/'scope.json').write_text(json.dumps(report,indent=2)+'\n');print('8 canonical baselines match; parts, gameplay, pivots exact; scoped files',report['per_asset_file_writes'])
