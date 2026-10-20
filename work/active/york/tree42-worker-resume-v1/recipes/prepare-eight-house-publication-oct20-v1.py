from pathlib import Path
import json,hashlib
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';S=L/'eight-house-integration-scope-oct20-v1';P=L/'eight-house-browser-packet-oct20-v1';O=L/'eight-house-root-publication-oct20-v1';O.mkdir(exist_ok=True)
def read(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def pin(p):return {'path':str(p.relative_to(R)),'sha256':sha(p),'bytes':p.stat().st_size}
def save(n,d):(O/n).write_text(json.dumps(d,indent=2)+'\n')
scope=read(S/'scope.json');ids=[a['asset_id']for a in scope['assets']];assert len(ids)==8
assert read(L/'eight-house-retained-export-oct20-v1/surface-equivalence.json')['status']=='PASS'
assert read(P/'result.json')['status']=='PASS';assert sha(P/'result.json')=='a96808489eb18f9b41fbba1c07b4e353d89fedbd08adcbfec608f19995f470b0'
writes=[]
for asset in scope['assets']:
 for w in asset['writes_after_required_checks']:
  p=L/'eight-house-binaries-oct20-v1'/w['source'];assert sha(p)==w['source_sha256'];writes.append({**w,'verified_worktree_source':str(p.relative_to(R))})
assert len(writes)==48
before=read(L/'current-index-input-oct20-v1/level-editor/library/3d-assets/index.json');after=read(P/'private-library/3d-assets/index.json');patch=[]
for aid in ids:
 b=next(x for x in before['assets']if x['id']==aid);a=next(x for x in after['assets']if x['id']==aid);patch.append({'asset_id':aid,'before':b,'after':a})
save('index-eight-entry-patch.json',{'scope':'Replace these eight entries only by ID, require each current entry equals before; preserve all other entries and top-level fields. Do not install private context index.','entries':patch})
retained={}
def keep(p,role):
 assert p.is_file(),p
 k=str(p.relative_to(R));retained.setdefault(k,{**pin(p),'roles':[]})['roles'].append(role)
for e in read(S/'retained-input-validation.json')['files']:keep(R/e['staged_path'],'approved editable or byte-identical raw export')
for folder in ['selected-generation-metadata-oct20-v1','seven-selected-image-input-oct20-v1','east-selected-image-input-oct20-v1','house-provenance-input-oct20-v1','surface-guard-recipe-oct20-v1','root-approvals-oct20-v1']:
 for p in (L/folder).rglob('*'):
  if p.is_file():keep(p,'selected synthesis inputs, raw response, protected composite, reference, or reproducible provenance')
for p in S.glob('*.json'):keep(p,'integration and approval binding evidence')
for folder in ['eight-house-editable-inspection-oct20-v1','eight-house-retained-export-oct20-v1','surface-guard-replay-oct20-v1']:
 for p in (L/folder).rglob('*'):
  if p.is_file()and p.suffix in ['.json','.py','.glb']:keep(p,'editable reproduction or exact surface equivalence evidence')
for name in ['result.json','config.json','authority.json','browser.mjs','admit-browser.py','map-before-insertion.png','map-revealed.png','map-after-reload.png']:
 p=P/name
 if p.is_file():keep(p,'passing actual editor candidate browser evidence')
for p in (L/'recipes').glob('*eight*oct20*.py'):keep(p,'reproduction and verification recipe')
for w in writes:keep(R/w['verified_worktree_source'],'exact publication candidate')
save('retention-closure.json',{'status':'PRIVATE_VERIFIED_CLOSURE_PENDING_ROOT_DURABLE_RETENTION','files':list(retained.values()),'file_count':len(retained),'bytes':sum(x['bytes']for x in retained.values()),'policy':'Retain these exact bytes under final York retention before deleting active inputs; aliases may be relocated only with explicit SHA bindings. Preserve approval chain originals referenced in approval-bindings.json. Root retains its browser review receipt separately. No canonical installation or final retention claimed.'})
plan={'status':'READY_FOR_ROOT_REVIEW_AND_GUARDED_PUBLICATION','assets':ids,'writes':writes,'canonical_before':{k:v for a in scope['assets']for k,v in a['canonical_before'].items()},'scene_patch':read(S/'map-proposal.json'),'proposed_scene':pin(S/'proposed-york.rhlos-map.json'),'index_patch':pin(O/'index-eight-entry-patch.json'),'retention_closure':pin(O/'retention-closure.json'),'proofs':[pin(P/'result.json'),pin(L/'eight-house-retained-export-oct20-v1/surface-equivalence.json'),pin(S/'seven-retained-pixel-validation.json'),pin(S/'east-retained-pixel-validation.json'),pin(S/'approval-bindings.json')],'root_transaction':['Acquire existing publication ownership/lock and verify every candidate SHA.','Verify current canonical scene SHA equals scene_patch.baseline_sha256, all 16 canonical_before pins, and eight current index entries equal before. If drift, stop and reconcile; no overwrite.','Create scoped rollback copies of only destinations to change plus scene/index; record previous existence for derivative paths.','Install 48 exact candidate files with atomic replace; patch only eight index entries; install exact 16-field scene hash patch. Preserve all other scene/index data.','Verify all installed hashes, eight descriptor/model source chains, derivative receipts, index/editor descriptors and unchanged scene remainder.','Retain exact closure and root screenshot review, then record publication receipt. Candidate browser PASS is scoped static editor proof, not full York mission completion.'],'excluded':['three unrelated stale preview repairs','foundation/eave house revisions','fog inputs/results','other pending York assets'],'canonical_writes_performed':False}
save('transaction.json',plan)
print(json.dumps({'writes':len(writes),'retention_files':len(retained),'retention_bytes':sum(x['bytes']for x in retained.values()),'transaction_sha256':sha(O/'transaction.json')}))
