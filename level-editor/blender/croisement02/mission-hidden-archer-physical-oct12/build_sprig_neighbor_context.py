"""Private parent context with only the declared foliage repair neighborhood removed."""
from pathlib import Path
import copy,json,struct,hashlib
import numpy as np
from build_retained_receiver_leaf_proof import load,arr,sha
from qualify import matrix
ROOT=Path(__file__).resolve().parents[4];BASE=ROOT/'level-editor/work/active/croisement02';OUT=BASE/'connected-sprig-candidate-v4/parent-context-v2';OUT.mkdir(exist_ok=False)
source=BASE/'full-parent-attachment-context-v1/untouched-full-parent.glb';d,b=load(source);before=sha(source);extra={};r=np.deg2rad(35);transforms={}
def walk(i,parent):
 transforms[i]=parent@matrix(d['nodes'][i])
 for child in d['nodes'][i].get('children',[]):walk(child,transforms[i])
for i in d['scenes'][d.get('scene',0)]['nodes']:walk(i,np.eye(4))
W=transforms[34];expected=np.array([[1,0,0,434],[0,0,1,0],[0,-1,0,741],[0,0,0,1]],float);assert np.max(abs(W-expected))<1e-10
kinds={1:'SCALAR',2:'VEC2',3:'VEC3',4:'VEC4'}
def add(a,index=False):
 a=np.asarray(a,dtype='<u4' if index else '<f4');a=a.reshape(-1,1) if a.ndim==1 else a
 vi=len(d['bufferViews']);raw=a.tobytes();extra[vi]=raw;d['bufferViews'].append(dict(buffer=0,byteOffset=0,byteLength=len(raw)))
 ac=dict(bufferView=vi,componentType=5125 if index else 5126,count=len(a),type=kinds[a.shape[1]])
 if a.shape[1]==3:ac.update(min=a.min(0).tolist(),max=a.max(0).tolist())
 d['accessors'].append(ac);return len(d['accessors'])-1
rows=[]
for pi,p in enumerate(d['meshes'][13]['primitives']):
 positions=arr(d,b,p['attributes']['POSITION']);world=(np.c_[positions,np.ones(len(positions))]@W.T)[:,:3];screen=np.c_[world[:,0],world[:,2]*np.sin(r)-world[:,1]*np.cos(r)];indices=arr(d,b,p['indices']).reshape(-1,3);result=[];new=[];affected=[]
 for ti,ids in enumerate(indices):
  xy=screen[ids]
  if (xy.max(0)<[497,14]).any() or (xy.min(0)>[515,29]).any():result.append(ids.tolist());continue
  poly=[(xy[k],np.eye(3)[k]) for k in range(3)];outside=[]
  for axis,bound,greater in [(0,497,True),(0,515,False),(1,14,True),(1,29,False)]:
   if len(poly)<3:break
   inside=[];rejected=[]
   for a,c in zip(poly,poly[1:]+poly[:1]):
    ia=a[0][axis]>=bound if greater else a[0][axis]<=bound;ic=c[0][axis]>=bound if greater else c[0][axis]<=bound
    (inside if ia else rejected).append(a)
    if ia!=ic:
     t=(bound-a[0][axis])/(c[0][axis]-a[0][axis]);hit=(a[0]+t*(c[0]-a[0]),a[1]+t*(c[1]-a[1]));inside.append(hit);rejected.append(hit)
   for j in range(1,len(rejected)-1):
    tri=[rejected[0],rejected[j],rejected[j+1]];xytri=np.array([v[0] for v in tri]);u=xytri[1]-xytri[0];v=xytri[2]-xytri[0];area=abs(u[0]*v[1]-u[1]*v[0])
    if area>1e-10:outside.append(tri)
   poly=inside
  # A bounding-box touch with no positive interior is unaffected.
  area=0 if len(poly)<3 else abs(sum(poly[k][0][0]*poly[(k+1)%len(poly)][0][1]-poly[k][0][1]*poly[(k+1)%len(poly)][0][0] for k in range(len(poly))))/2
  if area<=1e-8:result.append(ids.tolist());continue
  affected.append(ti)
  for tri in outside:
   offset=len(positions)+len(new);result.append([offset,offset+1,offset+2]);new.extend((ids,z[1]) for z in tri)
 if not affected:continue
 for name,ai in list(p['attributes'].items()):
  values=arr(d,b,ai).astype(float);ac=d['accessors'][ai]
  if ac.get('normalized'):values/=255 if ac['componentType']==5121 else 65535
  appended=np.array([w@values[ids] for ids,w in new]).reshape(-1,values.shape[1]);p['attributes'][name]=add(np.concatenate([values,appended]))
 for target in p.get('targets',[]):
  for name,ai in list(target.items()):
   values=arr(d,b,ai);appended=np.array([w@values[ids] for ids,w in new]).reshape(-1,values.shape[1]);target[name]=add(np.concatenate([values,appended]))
 p['indices']=add(np.array(result).ravel(),True);rows.append(dict(primitive=pi,affected_original_triangles=affected,new_boundary_vertices=len(new),retained_triangles=len(result)))
# Only the exact Tree04 crown and its two unchanged wood meshes are needed here.
out={k:copy.deepcopy(d[k]) for k in ['asset','extensionsUsed','extensionsRequired'] if k in d};out.update(scene=0,scenes=[{'nodes':[0,1,2]}],nodes=[],meshes=[copy.deepcopy(d['meshes'][i]) for i in [13,14,15]])
for ni,old in enumerate([34,35,37]):out['nodes'].append(dict(name=d['nodes'][old]['name'],mesh=ni,matrix=transforms[old].T.ravel().tolist()))
oldchannel=next(c for c in d['animations'][0]['channels'] if c['target']['node']==34);sampler=copy.deepcopy(d['animations'][0]['samplers'][oldchannel['sampler']]);out['animations']=[dict(name=d['animations'][0]['name'],samplers=[sampler],channels=[dict(sampler=0,target=dict(node=0,path='weights'))])]
accessors=set();materials=set()
for mesh in out['meshes']:
 for p in mesh['primitives']:
  accessors.update(p['attributes'].values());accessors.add(p['indices']);materials.add(p['material'])
  for target in p.get('targets',[]):accessors.update(target.values())
accessors.update([sampler['input'],sampler['output']]);am={old:i for i,old in enumerate(sorted(accessors))};mm={old:i for i,old in enumerate(sorted(materials))};out['accessors']=[copy.deepcopy(d['accessors'][i]) for i in sorted(accessors)];out['materials']=[copy.deepcopy(d['materials'][i]) for i in sorted(materials)]
for mesh in out['meshes']:
 for p in mesh['primitives']:
  p['attributes']={k:am[v] for k,v in p['attributes'].items()};p['indices']=am[p['indices']];p['material']=mm[p['material']]
  for target in p.get('targets',[]):
   for k in target:target[k]=am[target[k]]
sampler['input']=am[sampler['input']];sampler['output']=am[sampler['output']]
infos=[]
def texture_infos(value):
 if isinstance(value,dict):
  for k,v in value.items():
   if k.endswith('Texture') and isinstance(v,dict) and 'index' in v:infos.append(v)
   else:texture_infos(v)
 elif isinstance(value,list):
  for v in value:texture_infos(v)
texture_infos(out['materials']);tx=sorted({v['index'] for v in infos});tm={old:i for i,old in enumerate(tx)};out['textures']=[copy.deepcopy(d['textures'][i]) for i in tx]
for v in infos:v['index']=tm[v['index']]
ims=sorted({v['source'] for v in out['textures']});immap={old:i for i,old in enumerate(ims)};out['images']=[copy.deepcopy(d['images'][i]) for i in ims];out['samplers']=copy.deepcopy(d.get('samplers',[]))
for v in out['textures']:v['source']=immap[v['source']]
views=sorted({v['bufferView'] for v in out['accessors']}|{v['bufferView'] for v in out['images']});vm={old:i for i,old in enumerate(views)};out['bufferViews']=[];binary=bytearray()
for old in views:
 v=copy.deepcopy(d['bufferViews'][old]);raw=extra[old] if old in extra else b[v.get('byteOffset',0):v.get('byteOffset',0)+v['byteLength']];binary.extend(b'\0'*((-len(binary))%4));v.update(buffer=0,byteOffset=len(binary));binary.extend(raw);out['bufferViews'].append(v)
for v in out['accessors']+out['images']:v['bufferView']=vm[v['bufferView']]
binary.extend(b'\0'*((-len(binary))%4));out['buffers']=[dict(byteLength=len(binary))];payload=json.dumps(out,separators=(',',':')).encode();payload+=b' '*((-len(payload))%4);target=OUT/'retained-tree04-context.glb';target.write_bytes(struct.pack('<III',0x46546c67,2,28+len(payload)+len(binary))+struct.pack('<II',len(payload),0x4e4f534a)+payload+struct.pack('<II',len(binary),0x004e4942)+binary);assert sha(source)==before
(OUT/'report.json').write_text(json.dumps(dict(status='PRIVATE_PARENT_CONTEXT_REQUIRES_SAVED_REVIEW',source_sha256=before,output_sha256=sha(target),rows=rows,repair_art_box=[497,14,515,29],retained='Entire Tree04 crown outside repair plus unchanged two wood meshes. Original UV/color/morph attributes retained; only boundary intersections interpolated.',limits=['Candidate owner/receiver bodies must be imported separately, with their duplicate outside pieces hidden.','This is an integration diagnostic, not canonical replacement or source-fidelity approval.','Only Tree04 included; unrelated map assets and actor context excluded.']),indent=2)+'\n');print(target, target.stat().st_size,[(x['primitive'],len(x['affected_original_triangles'])) for x in rows])
