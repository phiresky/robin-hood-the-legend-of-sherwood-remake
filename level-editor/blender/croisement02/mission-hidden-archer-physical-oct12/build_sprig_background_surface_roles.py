"""Split retained local foliage surfaces onto their independently known background art."""
from pathlib import Path
import copy,json,hashlib,sys,numpy as np
from collections import Counter
from build_retained_receiver_leaf_proof import load,arr,sha
from qualify import matrix
ROOT=Path(__file__).resolve().parents[4];BASE=ROOT/'level-editor/work/active/croisement02';C=BASE/(sys.argv[1] if len(sys.argv)>1 else 'connected-sprig-candidate-v4');OUT=C/'parent-context-v5';OUT.mkdir(exist_ok=False)
source=C/'parent-context-v4/retained-tree04-context.glb';d,binraw=load(source);binary=bytearray(binraw);before=sha(source);mask=C/'surface-boundary-correction-v1';inputs=json.loads((mask/'parent-triangles.json').read_text());diff={v['key']:v for v in json.loads((mask/'parent-differences.json').read_text())};xy={v['key']:np.array(v['xy']) for v in inputs};old_report=json.loads((BASE/'temporal-v3-diagnostic-input/input/report.json').read_text());selected={v['front_triangle'] for v in old_report['triangle_records']}
# Reconstruct the saved source-triangle provenance without changing any geometry.
context_report=json.loads((source.parent/'report.json').read_text());affected=set(context_report['rows'][0]['affected_original_triangles']);original,ob=load(BASE/'full-parent-attachment-context-v1/untouched-full-parent.glb');orig_count=arr(original,ob,original['meshes'][13]['primitives'][0]['indices']).size//3
provenance=[]
for ti in range(orig_count):provenance.extend([ti]*(len(diff[f'0:{ti}']['triangles']) if ti in affected else 1))
p=d['meshes'][0]['primitives'][0];indices=arr(d,binraw,p['indices']).reshape(-1,3);assert len(provenance)==len(indices)
use=np.array([i in selected for i in provenance]);assert use.any() and (~use).any();old_indices=indices.copy()
def blob(raw):
 binary.extend(b'\0'*((-len(binary))%4));d['bufferViews'].append(dict(buffer=0,byteOffset=len(binary),byteLength=len(raw)));binary.extend(raw);return len(d['bufferViews'])-1
def values(a,kind):
 a=np.asarray(a,dtype='<u4' if kind=='SCALAR' else '<f4');d['accessors'].append(dict(bufferView=blob(a.tobytes()),componentType=5125 if kind=='SCALAR' else 5126,type=kind,count=a.size if kind=='SCALAR' else len(a)));return len(d['accessors'])-1
p['indices']=values(indices[~use].ravel(),'SCALAR');receiver=copy.deepcopy(p);receiver['indices']=values(indices[use].ravel(),'SCALAR');assert Counter(map(tuple,np.concatenate([indices[~use],indices[use]])))==Counter(map(tuple,old_indices))
bg=ROOT/'level-editor/library/mission-states/croisement02/resources/df7939d17d06ef4a9a930aeefafb8c9571b9bfc5dd982c2b39f4c04b0e2b58d2.png';assert sha(bg)==bg.stem;d['images'].append(dict(bufferView=blob(bg.read_bytes()),mimeType='image/png'));m=copy.deepcopy(d['materials'][p['material']]);tex=copy.deepcopy(d['textures'][m['pbrMetallicRoughness']['baseColorTexture']['index']]);tex['source']=len(d['images'])-1;d['textures'].append(tex);m['pbrMetallicRoughness']['baseColorTexture']['index']=len(d['textures'])-1
if 'emissiveTexture'in m:m['emissiveTexture']['index']=len(d['textures'])-1
m['name']='Native background on retained local receiver surface';d['materials'].append(m);receiver['material']=len(d['materials'])-1
node=copy.deepcopy(d['nodes'][0]);node['name']='Retained local native-background receiver';node['mesh']=len(d['meshes']);node['extras']=dict(source_role='static-receiver',native_identity='independently attributed background artwork; inherited physical motion remains inferred')
d['meshes'].append(dict(primitives=[receiver],weights=copy.deepcopy(d['meshes'][0]['weights'])));d['nodes'].append(node);d['scenes'][0]['nodes'].append(len(d['nodes'])-1);d['animations'][0]['channels'].append(dict(sampler=0,target=dict(node=len(d['nodes'])-1,path='weights')))
r=np.deg2rad(35);W=matrix(node);sam=d['animations'][0]['samplers'][0];times=arr(d,binraw,sam['input']).ravel();weights=arr(d,binraw,sam['output']).reshape(len(times),-1);uvs=[]
for frame in range(14):
 pos=arr(d,binraw,p['attributes']['POSITION']).astype(float)
 for target,w in zip(p.get('targets',[]),weights[frame]):pos+=arr(d,binraw,target['POSITION'])*w
 world=(np.c_[pos,np.ones(len(pos))]@W.T)[:,:3];uv=np.c_[world[:,0]/1792,(world[:,2]*np.sin(r)-world[:,1]*np.cos(r))/1152];uvs.append(values(uv,'VEC2'))
binary.extend(b'\0'*((-len(binary))%4));(OUT/'shared.bin').write_bytes(binary);d['buffers']=[dict(uri='shared.bin',byteLength=len(binary))];rows=[]
for frame,uv in enumerate(uvs):
 receiver['attributes']['TEXCOORD_0']=uv;path=OUT/f'frame-{frame:02}.gltf';path.write_text(json.dumps(d,separators=(',',':')));rows.append(dict(frame=frame,path=str(path),sha256=sha(path),clip_time=float(times[frame])))
assert sha(source)==before
(OUT/'report.json').write_text(json.dumps(dict(status='PRIVATE_SOURCE_ROLE_SPLIT_REQUIRES_CPU_AND_SAVED_REVIEW',source_sha256=before,shared_buffer_sha256=sha(OUT/'shared.bin'),background_sha256=sha(bg),frames=rows,source_front_triangles=sorted(selected),retained_background_triangles=int(use.sum()),outside_materials_unchanged=True,geometry_union_exact=True,limits=['No geometry/depth change: outstanding old front-card occlusions remain explicit.','Only retained pieces from41 original bounded front triangles receive independently established background artwork.','Per-phase UVs project exact native background through inherited physical motion; this is source-color qualification, not approval of that inferred motion.','Native source role is separate from physical staticness; no canonical integration claim.']),indent=2)+'\n');print('saved14 shared-buffer contexts',len(binary),'bytes',use.sum(),'background triangles')
