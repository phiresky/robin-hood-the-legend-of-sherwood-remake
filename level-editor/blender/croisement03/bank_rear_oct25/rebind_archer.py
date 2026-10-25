"""Bind approved archer drape to the exact-topology texture-only bank replacement."""
from pathlib import Path
import json,hashlib,shutil,struct
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';P=B/'mission-families-oct23-v2/archer02-publication-v1';O=B/'bank052-rear-correction-oct25-v3';sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest();load=lambda p:json.loads(Path(p).read_text());dump=lambda p,v:Path(p).write_text(json.dumps(v,indent=1)+'\n');old=B/'bank-publication-bank-oct24-v1/stage/3d-assets/croisement03/croisement03-group-052/model.glb';new=O/'library-shaped-v2/model.glb'
def glb(p):
 raw=p.read_bytes();n=struct.unpack_from('<I',raw,12)[0];return json.loads(raw[20:20+n]),raw[28+n:]
a,ab=glb(old);b,bb=glb(new)
for k in ['meshes','accessors','nodes','scenes','materials','textures','samplers']:assert a[k]==b[k],k
assert bb[:len(ab)]==ab
proof=P/'stage/bank-texture-only-rebind-oct25.json';dump(proof,{'status':'EXACT_TOPOLOGY_DEPENDENCY_REBIND','old_model_sha256':sha(old),'required_model_sha256':sha(new),'all_original_binary_bytes_identical':True,'geometry_nodes_materials_accessors_identical':True,'ledge_geometry_report_sha256':sha(P/'ledge-expectations.json'),'appearance_receipt':str(O/'appearance-gallery-v2/root-appearance-decision-oct25.json'),'appearance_receipt_sha256':sha(O/'appearance-gallery-v2/root-appearance-decision-oct25.json'),'scope':'Existing drape and ledge geometry results remain valid because all mesh bytes and transforms are identical. Only bank image0 changes. Old provenance describes original geometry binding; this supplement records release dependency.'})
plan=load(P/'plan.json');shutil.copy2(P/'plan.json',P/'plan-baseline-bank-oct25.json');plan['bank_precondition']['required_model_sha256']=sha(new);plan['bank_precondition']['texture_only_rebind']={'path':str(proof),'sha256':sha(proof)};plan['bank_precondition']['satisfied_at_prepare']=False;plan['bank_precondition']['note']='Install approved hidden-stone bank first; exact topology rebind proof preserves prior ledge geometry result.';plan['proofs'].append({'path':str(proof),'sha256':sha(proof)});dest=Path(plan['final_bundle'])/'contracts-stage/bank-texture-only-rebind-oct25.json';r={'source':str(proof),'target':str(dest),'old_sha256':None,'new_sha256':sha(proof),'operation':'create','kind':'retention_bundle_file'};plan['records'].insert(0,r)
bm=P/'stage/bundle-manifest.json';v=load(bm);v['files']['contracts-stage/bank-texture-only-rebind-oct25.json']=sha(proof);v['release_bank_dependency']=plan['bank_precondition'];dump(bm,v)
add=P/'stage/retention-additions.json';v=load(add);v['files'].append({'path':dest.parent.parent.name+'/contracts-stage/bank-texture-only-rebind-oct25.json','sha256':sha(proof),'bytes':proof.stat().st_size,'role':'exact topology dependency rebind'});v['update']['install_after_bank_052_model_sha256']=sha(new)
for f in v['files']:
 if f['path'].endswith('/retention.json'):f.update(sha256=sha(bm),bytes=bm.stat().st_size)
dump(add,v)
for r in plan['records']:
 if r['source']!='SET_AT_SEAL':r['new_sha256']=sha(r['source'])
 elif r.get('rows_source')==str(add):r['rows_sha256']=sha(add)
plan['counts']['records']=len(plan['records']);plan['counts']['by_kind']['retention_bundle_file']+=1;plan['counts']['bytes']=sum(Path(r['source']).stat().st_size for r in plan['records'] if r['source']!='SET_AT_SEAL');dump(P/'plan.json',plan)
s=(P/'execute_transaction.py').read_text();s=s.replace("BANK052_MODEL_SHA = '85555c0fad85720bdba47b855d914afaaccb1635f46cd73b34095ba4864f40a8'",f"BANK052_MODEL_SHA = '{sha(new)}'");(P/'execute_transaction_rebound_oct25.py').write_text(s);print('REBOUND',sha(P/'plan.json'))
