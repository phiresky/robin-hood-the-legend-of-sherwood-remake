"""Reconcile approved pending mission families against a transferred canonical snapshot."""
from pathlib import Path
import json,hashlib
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';S=B/'canonical-snapshot-oct25-v2';F=B/'mission-families-oct23-v2';D=B/'approved-family-binding-oct25-v1';D.mkdir(exist_ok=True)
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest();load=lambda p:json.loads(Path(p).read_text());pins={r['path']:r['sha256'] for r in load(S/'snapshot.json')['files']};ids={r['id'] for r in load(S/'mission-index.json')['entries']};report={'snapshot_sha256':sha(S/'snapshot.json'),'canonical_writes':False,'families':{}}
P=F/'mounds-06-00-publication-v1';plan=load(P/'plan.json');records=[]
for r in plan['records']:
 if r['source'] in (None,'SET_AT_SEAL'):continue
 assert sha(r['source'])==r['new_sha256'],r['source'];records.append({'source':r['source'],'sha256':r['new_sha256']})
protected=[];unknown=[]
for p,h in plan['protected'].items():
 if '/library/' in p:
  rel=p.split('/library/',1)[1];assert pins[rel]==h,rel;protected.append(rel)
 else:unknown.append({'path':p,'sha256':h})
for r in plan['index_rows']:assert r['id'] not in ids and r['contract']['path'] not in pins
report['families']['mounds06_00']={'status':'APPROVED_SOURCE_AND_LIBRARY_DEPENDENCIES_RECONCILED','plan':str(P/'plan.json'),'plan_sha256':sha(P/'plan.json'),'source_files_verified':len(records),'library_dependencies_verified':protected,'remaining_root_seal_checks':unknown,'new_rows':plan['index_rows'],'note':'Existing executor must re-seal shared retention/index and verify protected final artifacts; no stale whole-index seal is reused.'}
P=F/'archer02-publication-v1';st=load(P/'stage/contracts.json');fam=st['families']['archer02'];rows=fam['index_rows_proposed'];n=0
for rel,h in st['staged_files'].items():
 assert sha(P/'stage/library'/rel)==h,rel
 if rel.startswith('mission-states/croisement03/resources/'):assert pins[rel]==h
 n+=1
for r in rows:
 assert r['id'] not in ids and r['contract']['path'] not in pins
 for k in ['mission_data','level_data']:assert pins[r[k]['path']]==r[k]['sha256']
old='85555c0fad85720bdba47b855d914afaaccb1635f46cd73b34095ba4864f40a8';assert pins['3d-assets/croisement03/croisement03-group-052/model.glb']==old
report['families']['archer02']={'status':'APPROVED_CANDIDATES_BOUND_TO_INSTALLED_BANK','verified_staged_files':n,'new_rows':rows,'bank_model_sha256':old,'ledge_expectations_sha256':sha(P/'ledge-expectations.json'),'reproduction_sha256':sha(P/'reproduction.json'),'loader_sha256':sha(P/'stage-loader-validation.json'),'approval_receipt_sha256':st['approval']['receipt_sha256'],'release_remaining':'Prepare additive retention/guarded transaction from current transferred retention. If bank052 texture installs first, rebind to exact-topology texture-only proof; do not weaken dependency guard.'}
(D/'binding.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:v['status'] for k,v in report['families'].items()}))
