from pathlib import Path
import json,hashlib,struct,copy,shutil
B=Path(__file__).resolve().parent.parent;I=Path(__file__).resolve().parent;S=B/'canonical-snapshot-v88/library';O=I/'publication-v3';assert not O.exists();O.mkdir()
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,x):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,indent=2)+'\n')
assert json.loads((I/'packed-gpu-proof-v3/comparison-v1.json').read_text())['status']=='PASS_EXACT_ALL14_COLOR_AND_DEPTH'
assert json.loads((I/'editable-v3/report.json').read_text())['source_model_sha256']==h(I/'packed-v3/model.glb')
source=B/'coherent-owner-body-v27/phase-00.glb';raw=source.read_bytes();n=struct.unpack_from('<I',raw,12)[0];g=json.loads(raw[20:20+n]);blob=raw[28+n:];old=copy.deepcopy(g);g.pop('animations',None)
for mesh in g['meshes']:
 mesh.pop('weights',None)
 for p in mesh['primitives']:p.pop('targets',None)
for node in g['nodes']:node.pop('weights',None)
# Default zero-weight phase only: no buffer, material, image, index, UV or transform edits.
j=json.dumps(g,separators=(',',':')).encode();j+=b' '*(-len(j)%4);r=struct.pack('<III',0x46546c67,2,28+len(j)+len(blob))+struct.pack('<II',len(j),0x4e4f534a)+j+struct.pack('<II',len(blob),0x004e4942)+blob
static='3d-assets/croisement02/croisement02-tree-42/model.glb';p=O/'library'/static;p.parent.mkdir(parents=True);p.write_bytes(r)
motion='mission-states/croisement02/reviewed-tree42-motion-v1/model.glb';p=O/'library'/motion;p.parent.mkdir(parents=True);shutil.copyfile(I/'packed-v3/model.glb',p)
desc='3d-assets/croisement02/croisement02-tree-42/asset.json';d=json.loads((S/desc).read_text());d['resources']=[];save(O/'library'/desc,d)
changes=[]
for p in sorted((S/'mission-states/croisement02/reviewed-tree42-motion-v1/contracts').glob('*.json')):
 d=json.loads(p.read_text());assert len(d['physical']['targets'])==1;t=d['physical']['targets'][0];assert t['id']=='tree42-motion';t['source']['model_sha256']=h(O/'library'/motion)
 for replacement in d['static_replacements']:assert replacement['asset_id']=='croisement02-tree-42';replacement['model_sha256']=h(O/'library'/static)
 dest=O/'library'/p.relative_to(S);save(dest,d);changes.append({'path':str(p.relative_to(S)),'before_sha256':h(p),'after_sha256':h(dest),'changed_fields':['physical.targets[0].source.model_sha256','static_replacements[*].model_sha256']})
assert len(changes)==8
for rel in [static,motion,desc]:changes.append({'path':rel,'before_sha256':h(S/rel),'after_sha256':h(O/'library'/rel)})
plan={'status':'PRIVATE_RESOURCES_PREPARED_NOT_PUBLICATION_READY','model_sha256':h(I/'packed-v3/model.glb'),'snapshot':str(B/'canonical-snapshot-v88/snapshot.json'),'changes':changes,'index_edits_pending':[{'path':'mission-states/index.json','guard_sha256':h(S/'mission-states/index.json'),'scope':'Only eight matching contract sha256 fields'},{'path':'3d-assets/index.json','guard_sha256':h(S/'3d-assets/index.json'),'scope':'Only croisement02-tree-42 descriptor hash/editor.resources, and refreshed lossy receipt fields'}],'preservation':{'mission_contract_other_fields':'unchanged','static_descriptor_parts_and_gameplay':'exact','static_buffer_bytes':'exact phase00','static_material_images_uv_indices_transforms':'exact phase00','static_json_omissions':['animations','mesh weights','primitive morph targets','node weights']},'proofs':{str(p):h(p)for p in [I/'packed-gpu-proof-v3/comparison-v1.json',I/'packed-v3/payload-verification.json',I/'packed-v3/loader-verification.json',I/'editable-v3/report.json']},'remaining':['Independent static model loader/GPU phase0 verification','Derive static lossy and receipt against staged model; verify source fidelity','Refresh snapshot hashes under root authority if canonical indexes changed','Root all8 mission/library browser checks','Root transactional resources-first manifests-last guarded installation and rollback']};save(O/'plan.json',plan);print(O/'plan.json')
