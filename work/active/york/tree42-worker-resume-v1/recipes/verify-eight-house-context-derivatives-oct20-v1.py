"""Pin exact current surrounding model derivatives into the private catalog."""
from pathlib import Path
import json,hashlib,os,sys
L=Path('work/active/york/tree42-worker-resume-v1');I=L/'context-derivatives-input-oct20-v1';O=L/'eight-house-browser-packet-oct20-v1';P=O/'private-library';sha=lambda p:hashlib.file_digest(p.open('rb'),'sha256').hexdigest()
for r in json.loads((I/'transfer.json').read_text())['files']:
 p=I/r['path'];assert sha(p)==r['sha256'];dest=P/Path(r['path']).relative_to('level-editor/library');dest.parent.mkdir(parents=True,exist_ok=True)
 if not dest.exists():os.link(p,dest)
 assert sha(dest)==r['sha256']
context=json.loads((O/'current-context-index.json').read_text())['assets'];chains=[];preview_source_mismatches=[]
for e in context:
 modelhash=sha(P/'3d-assets'/e['model']);lossyhash=None
 for key in ['lossy_model','preview_model']:
  if key not in e:continue
  p=P/'3d-assets'/e[key];receipt=json.loads(Path(str(p)+'.receipt.json').read_text());actual=sha(p);assert receipt['output']==actual
  allowed={modelhash} if key=='lossy_model'else{modelhash,lossyhash}
  if receipt['source']not in allowed:
   assert key=='preview_model',(e['id'],key,'wrong source chain')
   preview_source_mismatches.append({'asset':e['id'],'receipt_source':receipt['source'],'current_model':modelhash,'current_lossy':lossyhash})
  if key=='lossy_model':lossyhash=actual
  chains.append({'asset':e['id'],'kind':key,'source':receipt['source'],'output':actual,'receipt_sha256':sha(Path(str(p)+'.receipt.json'))})
sys.path.insert(0,'level-editor/refinement');from asset_index import write_asset_index
index=write_asset_index(P/'3d-assets');byid={e['id']:e for e in index['assets']};diff=[]
for e in context:
 if byid[e['id']]!=e:diff.append({'asset':e['id'],'different_keys':[k for k in e.keys()|byid[e['id']].keys()if e.get(k)!=byid[e['id']].get(k)]})
for difference in diff:
 assert difference['different_keys']==['model_sha256'],difference
 original=next(e for e in context if e['id']==difference['asset']);assert original['model_sha256']==sha(P/'3d-assets'/original['model'])
# Preserve additional verified model pins present in the actual current catalog.
for original in context:byid[original['id']]=original
index={'version':1,'assets':sorted(byid.values(),key=lambda e:e['id'])}
from asset_index import validate_asset_index,encoded
validate_asset_index(P/'3d-assets',index);(P/'3d-assets/index.json').write_bytes(encoded(index))
(O/'context-derivative-validation.json').write_text(json.dumps({'status':'CURRENT_CONTEXT_EXACT_WITH_STALE_PREVIEW_RECEIPTS'if preview_source_mismatches else'PASS_CURRENT_CONTEXT_DERIVATIVES_AND_CATALOG_EQUIVALENCE','preview_source_mismatches':preview_source_mismatches,'files_verified':len(json.loads((I/'transfer.json').read_text())['files']),'chains':chains,'context_assets':len(context),'private_index_assets':len(index['assets']),'private_index_sha256':sha(P/'3d-assets/index.json'),'all_context_catalog_entries_equal_current':True},indent=2)+'\n');print('PASS',len(chains),'derivative chains;',len(context),'current entries exact; stale previews',len(preview_source_mismatches))
