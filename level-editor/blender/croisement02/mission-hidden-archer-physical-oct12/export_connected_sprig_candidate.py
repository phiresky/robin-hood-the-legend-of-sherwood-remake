"""Private source-textured, fourteen-phase connected foliage proof export."""
from pathlib import Path
import copy,json,struct,hashlib,argparse
import numpy as np
from PIL import Image
from build_retained_receiver_leaf_proof import load,arr,sha,DIMS,TYPES
ROOT=Path(__file__).resolve().parents[4];BASE=ROOT/'level-editor/work/active/croisement02';INPUT=BASE/'temporal-v3-diagnostic-input/input';OUT=BASE/'connected-sprig-candidate-v2'
r=np.deg2rad(35);ray=np.array([0,np.sin(r),np.cos(r)])
def world(q):return np.c_[q[:,0],-np.cos(r)*q[:,1]+np.sin(r)*q[:,2],np.sin(r)*q[:,1]+np.cos(r)*q[:,2]]
def project(w):return np.c_[w[:,0],w[:,2]*np.sin(r)-w[:,1]*np.cos(r)]
def orient_faces(vertices,faces):
 from collections import defaultdict
 faces=faces.copy();edges=defaultdict(list)
 for i,face in enumerate(faces):
  for a,b in zip(face,np.roll(face,-1)):edges[tuple(sorted((int(a),int(b))))].append((i,1 if a<b else -1))
 assert all(len(x)==2 for x in edges.values())
 adjacent=defaultdict(list)
 for uses in edges.values():
  (a,sa),(b,sb)=uses;adjacent[a].append((b,-sa*sb));adjacent[b].append((a,-sa*sb))
 signs=np.zeros(len(faces),int);signs[0]=1;stack=[0]
 while stack:
  i=stack.pop()
  for j,factor in adjacent[i]:
   wanted=signs[i]*factor
   if signs[j]:assert signs[j]==wanted
   else:signs[j]=wanted;stack.append(j)
 assert (signs!=0).all();faces[signs<0]=faces[signs<0][:,[0,2,1]];tri=vertices[faces]
 if np.einsum('ij,ij->i',tri[:,0],np.cross(tri[:,1],tri[:,2])).sum()<0:faces=faces[:,[0,2,1]]
 return faces
def main():
 global OUT
 parser=argparse.ArgumentParser();parser.add_argument('--output');parser.add_argument('--native-background-receiver',action='store_true');parser.add_argument('--anchored-root-motion',action='store_true');parser.add_argument('--owner',default='connected-sprig-owner-v4');parser.add_argument('--receiver',default='connected-sprig-receiver-v1');args=parser.parse_args()
 if args.output:OUT=BASE/args.output
 OUT.mkdir(exist_ok=False);source=INPUT/'untouched-bounded-comparator.glb';d,b=load(source);original_sha=sha(source);front,back=d['meshes'][0]['primitives']
 owner=np.load(BASE/args.owner/'solid-mesh.npz');receiver=np.load(BASE/args.receiver/'solid-mesh.npz');q=owner['art_depth_vertices'];W=np.array(d['nodes'][0]['matrix']).reshape(4,4).T
 # Centroid motion provides bounded inferred sway, not tracked native leaf identity.
 y,x=np.mgrid[9:40,490:526];points=np.c_[x.ravel()+.5,y.ravel()+.5];regions=[(497,17,503,24),(501,14,512,22),(502,21,515,29)];centroids=[]
 for i in range(14):
  alpha=np.array(Image.open(INPUT/f'independent-native-windows/frame-{i:02}-source-window.png'))[:,:,3].ravel()>0;row=[]
  for x0,y0,x1,y1 in regions:
   use=alpha&(points[:,0]>=x0)&(points[:,0]<x1)&(points[:,1]>=y0)&(points[:,1]<y1);row.append(points[use].mean(0))
  centroids.append(row)
 shifts=np.array(centroids)-np.array(centroids)[0];centers=np.array([[499.5,20.5],[506.5,18],[509,24.5]])
 weights=np.exp(-np.sum((q[:,None,:2]-centers[None,:,:])**2,axis=2)/14);weights/=weights.sum(1)[:,None]
 posed=[q.copy()for _ in range(14)]
 motion_blend=np.clip((np.linalg.norm(q[:,:2]-[498.4,20.7],axis=1)-2.5)/3,0,1) if args.anchored_root_motion else np.ones(len(q))
 for i in range(14):posed[i][:,:2]+=(weights@shifts[i])*motion_blend[:,None]
 owner_world=world(q);origin=world(np.array([[505,23,945.]]))[0];owner_pos=owner_world-origin;owner_morph=[world(p)-owner_world for p in posed[1:]]
 animation=d['animations'][0];sam=animation['samplers'][0];times=arr(d,b,sam['input']).reshape(-1);phaseweights=arr(d,b,sam['output']).reshape(len(times),-1)
 # Exact barycentric outside pieces from bounded source cards. Interior replaced privately.
 outside=[];bounds=(497,14,515,29)
 for p in [front,back]:
  positions=arr(d,b,p['attributes']['POSITION']);screen=project((np.c_[positions,np.ones(len(positions))]@W.T)[:,:3]);pieces=[]
  for ids in arr(d,b,p['indices']).reshape(-1,3):
   poly=[(screen[j],np.eye(3)[k])for k,j in enumerate(ids)]
   for axis,bound,greater in [(0,bounds[0],True),(0,bounds[2],False),(1,bounds[1],True),(1,bounds[3],False)]:
    if len(poly)<3:break
    inside=[];rejected=[]
    for a,c in zip(poly,poly[1:]+poly[:1]):
     ia=a[0][axis]>=bound if greater else a[0][axis]<=bound;ic=c[0][axis]>=bound if greater else c[0][axis]<=bound
     (inside if ia else rejected).append(a)
     if ia!=ic:
      t=(bound-a[0][axis])/(c[0][axis]-a[0][axis]);hit=(a[0]+t*(c[0]-a[0]),a[1]+t*(c[1]-a[1]));inside.append(hit);rejected.append(hit)
    if len(rejected)>=3:
     for j in range(1,len(rejected)-1):pieces.extend([(ids,z[1])for z in [rejected[0],rejected[j],rejected[j+1]]])
    poly=inside
  attributes={}
  for name,accessor in p['attributes'].items():
   original=arr(d,b,accessor);a=d['accessors'][accessor];values=original.astype(float)
   if a.get('normalized'):values/=255 if a['componentType']==5121 else 65535
   attributes[name]=np.array([w@values[ids]for ids,w in pieces])
  morph=[np.array([w@arr(d,b,t['POSITION'])[ids]for ids,w in pieces])for t in p['targets']]
  outside.append((attributes,morph,p['material']))
 rows=[]
 for frame in range(14):
  native,nb=load(INPUT/f'temporal-native-materials-v3/frame-{frame:02}.glb');out={'asset':{'version':'2.0','generator':'private connected physical foliage source proof'},'scene':0,'scenes':[{'nodes':[0,1,2]}],'nodes':[],'meshes':[],'materials':[],'textures':[],'images':[],'samplers':[],'bufferViews':[],'accessors':[],'buffers':[{}]};binary=bytearray()
  def blob(data):
   binary.extend(b'\0'*((-len(binary))%4));start=len(binary);binary.extend(data);out['bufferViews'].append(dict(buffer=0,byteOffset=start,byteLength=len(data)));return len(out['bufferViews'])-1
  def values(a,kind,index=False):
   a=np.asarray(a,dtype='<u4'if index else'<f4').reshape(-1,DIMS[kind]);item=dict(bufferView=blob(a.tobytes()),componentType=5125 if index else 5126,count=len(a),type=kind)
   if kind=='VEC3':item.update(min=a.min(0).tolist(),max=a.max(0).tolist())
   out['accessors'].append(item);return len(out['accessors'])-1
  def material(doc,data,index):
   mat=copy.deepcopy(doc['materials'][index]);cache={}
   for field in [mat.get('pbrMetallicRoughness',{}).get('baseColorTexture'),mat.get('emissiveTexture')]:
    if field is None:continue
    ti=field['index']
    if ti not in cache:
     tx=copy.deepcopy(doc['textures'][ti]);im=doc['images'][tx['source']];bv=doc['bufferViews'][im['bufferView']];raw=data[bv.get('byteOffset',0):bv.get('byteOffset',0)+bv['byteLength']];out['images'].append(dict(bufferView=blob(raw),mimeType=im['mimeType']));tx['source']=len(out['images'])-1
     if 'sampler'in tx:out['samplers'].append(copy.deepcopy(doc['samplers'][tx['sampler']]));tx['sampler']=len(out['samplers'])-1
     out['textures'].append(tx);cache[ti]=len(out['textures'])-1
    field['index']=cache[ti]
   out['materials'].append(mat);return len(out['materials'])-1
  observed=material(d,b,front['material']);inferred=material(d,b,back['material']);native_mat=material(native,nb,native['meshes'][0]['primitives'][0]['material'])
  receiver_mat=observed
  if args.native_background_receiver:
   background=ROOT/'level-editor/library/mission-states/croisement02/resources/df7939d17d06ef4a9a930aeefafb8c9571b9bfc5dd982c2b39f4c04b0e2b58d2.png'
   assert sha(background)==background.stem
   out['images'].append(dict(bufferView=blob(background.read_bytes()),mimeType='image/png'))
   old=out['materials'][observed];texture=copy.deepcopy(out['textures'][old['pbrMetallicRoughness']['baseColorTexture']['index']]);texture['source']=len(out['images'])-1;out['textures'].append(texture)
   new=copy.deepcopy(old)
   new['pbrMetallicRoughness']['baseColorTexture']['index']=len(out['textures'])-1
   if 'emissiveTexture'in new:new['emissiveTexture']['index']=len(out['textures'])-1
   new['name']='Exact native background artwork on reconstructed receiver';out['materials'].append(new);receiver_mat=len(out['materials'])-1
  def body(vertices,faces,frontmat,frontuv,backuv,morph=None):
   faces=orient_faces(vertices,faces);tri=vertices[faces];n=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]);normal=np.zeros_like(vertices)
   for j in range(3):np.add.at(normal,faces[:,j],n)
   normal/=np.linalg.norm(normal,axis=1)[:,None];attrs={'POSITION':values(vertices,'VEC3'),'NORMAL':values(normal,'VEC3'),'COLOR_0':values(np.ones_like(vertices),'VEC3')};targets=[{'POSITION':values(m,'VEC3')}for m in morph]if morph else[];parts=[]
   for selected,mat,uv in [(n@ray>=0,frontmat,frontuv),(n@ray<0,inferred,backuv)]:
    p=dict(mode=4,material=mat,indices=values(faces[selected].ravel(),'SCALAR',True),attributes=dict(attrs,TEXCOORD_0=values(uv,'VEC2')))
    if targets:p['targets']=targets
    parts.append(p)
   result=dict(primitives=parts)
   if morph:result['weights']=[0]*len(morph)
   return result
  backuv=np.c_[(q[:,0]-140)/756,q[:,1]/570];out['meshes'].append(body(owner_pos,owner['triangles'],native_mat,posed[frame][:,:2]/[1792,1152],backuv,owner_morph))
  rq=receiver['art_depth_vertices'];out['meshes'].append(body(world(rq)-origin,receiver['triangles'],receiver_mat,(rq[:,:2]/[1792,1152] if args.native_background_receiver else np.c_[(rq[:,0]-140)/756,rq[:,1]/570]),np.c_[(rq[:,0]-140)/756,rq[:,1]/570]))
  exterior=[]
  for i,(attrs,morph,mat)in enumerate(outside):
   p=dict(mode=4,material=observed if i==0 else inferred,attributes={name:values(a,'VEC'+str(a.shape[1]))for name,a in attrs.items()},targets=[{'POSITION':values(m,'VEC3')}for m in morph]);exterior.append(p)
  out['meshes'].append(dict(primitives=exterior,weights=d['meshes'][0]['weights']))
  out['nodes']=[dict(name='Connected source-owned foliage cluster',mesh=0,translation=origin.tolist(),extras=dict(source_role='source-owner')),dict(name='Reconstructed complementary crown receiver',mesh=1,translation=origin.tolist(),extras=dict(source_role='static-receiver',native_identity=('independently verified native background layer' if args.native_background_receiver else 'unresolved existing crown complement'))),dict(copy.deepcopy(d['nodes'][0]),name='Exact outside barycentric source pieces',mesh=2,extras=dict(source_role='static-receiver'))]
  ins=values(times,'SCALAR');outs=values(phaseweights.reshape(-1),'SCALAR');out['animations']=[dict(name=animation['name'],samplers=[dict(input=ins,output=outs,interpolation='STEP')],channels=[dict(sampler=0,target=dict(node=node,path='weights'))for node in [0,2]])]
  binary.extend(b'\0'*((-len(binary))%4));out['buffers'][0]['byteLength']=len(binary);payload=json.dumps(out,separators=(',',':')).encode();payload+=b' '*((-len(payload))%4);target=OUT/f'frame-{frame:02}.glb';target.write_bytes(struct.pack('<III',0x46546c67,2,28+len(payload)+len(binary))+struct.pack('<II',len(payload),0x4e4f534a)+payload+struct.pack('<II',len(binary),0x004e4942)+binary)
  rows.append(dict(frame=frame,path=str(target),sha256=sha(target),clip_time=float(times[frame]),bytes=target.stat().st_size))
 assert sha(source)==original_sha
 report=dict(status='PRIVATE_COMPLETE_BOUNDED_CANDIDATE_REQUIRES_SAVED_AUDIT_AND_GEOMETRY_REVIEW',frames=rows,original_sha256=original_sha,source_texture_bytes='Copied unchanged; native14, observed receiver front and existing inferred backs.',pose_inference=dict(method='Three source-region alpha centroid shifts, blended spatially over the connected branch mesh. Not individual leaf tracking or observed depth.',regions=regions,centroid_shifts=shifts.tolist()),receiver='Scoped reconstructed crown appearance; complement native identity unresolved. Protected wood absent from bounded scope and untouched.',outside='Original bounded geometry outside [497,14,515,29] subdivided barycentrically with original UV/colors/morphs. Full parent immutable; whole-tree integration deferred.',limits=['No actual browser/source fidelity pass claimed.','Two new closed bodies and intended common attachment need contact review.','Unknown back appearance reuses prior same-asset material, not a new approved fill.','Old exact-depth diagnostic must record intentional inferred-depth change.','No whole-map/native qualification or canonical publication.'])
 if args.anchored_root_motion:report['pose_inference']['anchored_root']={'art_position':[498.4,20.7],'fixed_radius':2.5,'blend_distance':3,'rationale':'The physical woody attachment stays fixed while the outer foliage sways; no uniform camera-depth offset.'}
 if args.native_background_receiver:report.update(receiver='Exact native background artwork on reconstructed receiver front; physical depth still inferred.',native_background_receiver=True,background_sha256=sha(background),source_texture_bytes='Native owner frames unchanged; receiver front uses exact independently attributed background PNG; outside and inferred back materials unchanged.')
 (OUT/'construction.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(dict(models=len(rows),bytes=sum(x['bytes']for x in rows),out=str(OUT))))
if __name__=='__main__':main()
