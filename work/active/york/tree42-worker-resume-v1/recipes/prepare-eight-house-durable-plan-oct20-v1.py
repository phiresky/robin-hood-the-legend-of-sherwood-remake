from pathlib import Path
import json,hashlib,copy
R=Path.cwd();L=Path('work/active/york/tree42-worker-resume-v1');O=L/'eight-house-durable-retention-plan-oct20-v1';Q=L/'eight-house-installed-browser-oct20-v1';S=L/'eight-house-integration-scope-oct20-v1';root_inputs=L/'root-final-retention-input-oct20-v1'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_text())
closure=read(L/'eight-house-installed-retention-oct20-v2/closure.json');files=[]
def add(source,destination=None,roles=None):
 source=Path(source);dest=destination or str(source);assert not Path(dest).is_absolute() and '..'not in Path(dest).parts
 old=next((r for r in files if r['path']==dest),None);row={'source':str(source),'path':dest,'sha256':sha(source),'bytes':source.stat().st_size,'roles':roles or []}
 if old:assert old['sha256']==row['sha256']
 else:files.append(row)
for r in closure['files']:
 assert sha(Path(r['path']))==r['sha256'];add(r['path'],roles=r['roles'])
assert read(Q/'result.json')['status']=='PASS'
for name in ['result.json','interaction-result.json','map-before-insertion.png','map-revealed.png','map-after-reload.png','saved-document.rhlos-map.json','root-browser-run-v1/admission.json']:
 add(Q/name,roles=['installed eight-house browser terminal evidence'])
for p in root_inputs.rglob('*.json'):add(p,roles=['root review, publication receipt or prior retention baseline'])
for p in Path('level-editor/refinement').rglob('*.py'):add(p,'tools/refinement/'+str(p.relative_to('level-editor/refinement')),['portable exporter support'])
for p in (O/'portable-tools').glob('*.py'):add(p,'portable-tools/'+p.name,['portable retained-worker exporter'])
helper=Path('work/active/croisement02/tree42-source1-current-v1/canonical-integration-v1/postinstall-eight-mission-v3/shared_admission.py');add(helper,'portable-tools/shared_admission.py',['existing shared FIFO implementation; pool is explicit runtime argument'])
retained=read(S/'retained-input-validation.json')['files'];approvals=read(S/'approval-bindings.json')['rows'];seven={r['asset']:r for r in read(S/'synthesis-retention-bindings.json')['assets']};east=read(S/'east-retained-pixel-validation.json')['rows'];assets=[]
def ref(path):
 row=next(r for r in files if r['source']==str(path));return {'path':row['path'],'sha256':row['sha256']}
def byhash(digest):
 rows=[r for r in files if r['sha256']==digest];assert rows,digest
 row=rows[0];return {'path':row['path'],'sha256':digest}
for approval in approvals:
 aid=approval['asset_id'];worker=next(r for r in retained if r['asset']==aid and r['staged_path'].endswith('.blend'));raw=next(r for r in retained if r['asset']==aid and r['staged_path'].endswith('.glb'));entry={'asset_id':aid,'published_library_entry':'level-editor/library/3d-assets/york/'+aid+'/model.glb','published_model_sha256':approval['staged_model_sha256'],'editable':ref(worker['staged_path']),'approved_raw_export':ref(raw['staged_path']),'approval':{'receipt':ref(approval['approval_receipt']),'scope_manifest':byhash(approval['scope_manifest_sha256']),'card_id':approval['card_id'],'scope':approval['approved_scope']},'appearance_states':'Approved static house only','reproduction':{'entrypoint':'portable-tools/run.py','arguments':['--asset',aid,'--output','FRESH_OUTPUT','--pool','CURRENT_SHARED_RENDER_POOL'],'scope':'Fresh semantic reproduction from packed editable; API images retained for provenance, no external API call needed.'}}
 if aid in seven:
  spec=seven[aid];entry['synthesis']=[{'raw':byhash(spec['generated_raw_sha256']),'selected_composite':byhash(spec['selected_composite_sha256'])}]
 else:entry['synthesis']=[{'scope':r['asset'],'raw':byhash(r['raw_sha256']),'selected_composite':byhash(r['composite_sha256'])}for r in east]
 assets.append(entry)
portable={'schema_version':1,'map':'york','scope':'Eight installed approved static house assets only; full York remains incomplete.','assets':assets,'files':[{k:v for k,v in r.items()if k!='source'}for r in files],'external_dependencies':[{'kind':'runtime','name':'Blender','version_observed':'5.2.2 LTS','role':'Packed editable export; Blender-bundled Python and glTF exporter'},{'kind':'runtime','name':'Python 3','role':'Standard library coordinator; Linux procfs/fcntl and existing four-slot shared render pool'},{'kind':'review-only','role':'Browser proof records original current runtime/package hashes. Replaying editor browser proof needs that runtime; this bundle reproduces standalone assets without it.'}],'path_resolution':'All operational paths above resolve relative to this bundle root. Historical metadata absolute paths are immutable provenance, never used for portable reproduction. No source checkout or paid API is required.'}
(O/'portable-manifest.json').write_text(json.dumps(portable,indent=2)+'\n');add(O/'portable-manifest.json','portable-manifest.json',['portable bundle manifest'])
base=next(root_inputs.rglob('retention.json'));history=read(base);merged=copy.deepcopy(history);prefix='eight-houses-oct20-v1/bundle/';oldids={a['asset_id']for a in history['assets']};assert not oldids&{a['asset_id']for a in assets}
def relocate(obj):
 if isinstance(obj,list):return [relocate(x)for x in obj]
 if isinstance(obj,dict):
  return {k:(prefix+v if k in ('path','entrypoint') and isinstance(v,str) else relocate(v))for k,v in obj.items()}
 return obj
for a in assets:
 b=relocate(a);b['editable_sha256']=b['editable']['sha256'];b['editable']=b['editable']['path'];b['final_raw_synthesis']=b['synthesis'][-1]['raw'];b['selected_composite']=b['synthesis'][-1]['selected_composite'];b['status']='APPROVED_INSTALLED_BROWSER_VERIFIED_STATIC_SCOPE';merged['assets'].append(b)
merged['files'].extend({'path':prefix+r['path'],'sha256':r['sha256'],'bytes':r['bytes'],'roles':r['roles']}for r in files);merged['whole_map_complete']=False;merged['status']='VERIFIED_HISTORICAL_AND_EIGHT_HOUSE_COMPLETED_SUBSET';merged['additive_eight_house_update']={'prior_sha256':sha(base),'preserved_asset_ids':sorted(oldids),'added_asset_ids':[a['asset_id']for a in assets],'bundle':prefix,'installed_browser':ref(Q/'result.json'),'limitations':['No whole-map mission parity claim. Three separate preview-chain repair records retained as evidence only, not extra completed asset claims.','Retained worker exporter is packaged for portability; new durable-location reproduction should be run and checked before deleting active inputs.']};merged['additive_eight_house_update']['installed_browser']['path']=prefix+merged['additive_eight_house_update']['installed_browser']['path'];(O/'retention-proposed.json').write_text(json.dumps(merged,indent=2)+'\n')
plan={'status':'ROOT_REVIEW_READY_ADDITIVE_RETENTION_COPY_AND_MERGE','destination_bundle_root':'level-editor/work/final/york/eight-houses-oct20-v1/bundle','copy_files':files,'file_count':len(files),'bytes':sum(r['bytes']for r in files),'retention_merge':{'destination':'level-editor/work/final/york/retention.json','before_sha256':sha(base),'source':str(O/'retention-proposed.json'),'source_sha256':sha(O/'retention-proposed.json'),'preserve_historical_entries':True,'append_assets':len(assets),'whole_map_complete':False},'source_closure':{'path':str(L/'eight-house-installed-retention-oct20-v2/closure.json'),'sha256':sha(L/'eight-house-installed-retention-oct20-v2/closure.json'),'file_count':606},'policy':'Verify all source hashes and current retention before copying; install bundle immutably before additive manifest update; never overwrite a different existing bundle. Root owns final writes.'};(O/'plan.json').write_text(json.dumps(plan,indent=2)+'\n');print(plan['file_count'],plan['bytes'],sha(O/'plan.json'))
