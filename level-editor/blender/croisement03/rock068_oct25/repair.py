"""Separate a zero-thickness ground-art flap from the closed rock body; preserve visible triangles."""
from pathlib import Path
import sys,json,hashlib,struct,copy,numpy as np
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';H=B/'rocks-completion-oct24-v1';D=B/'rock068-repair-oct25-v1';sys.path.insert(0,str(B/'mission-families-oct23-v2/tools'));import glbio
src=H/'candidates/group-068-v3/model.glb';doc,buf=glbio.load(src);old=copy.deepcopy(doc);raw=src.read_bytes();n=struct.unpack_from('<I',raw,12)[0];binary=bytearray(raw[28+n:]);mesh=next(m for m in doc['meshes'] if m['name']=='building-068');front,back=mesh['primitives'][:2]
def data(p):return glbio.accessor(doc,buf,p['attributes']['POSITION']),glbio.accessor(doc,buf,p['indices']).reshape(-1,3)
V,F=data(front);W,G=data(back);key=lambda pts:tuple(sorted(tuple(float(v) for v in x) for x in pts));fm={key(V[t]):i for i,t in enumerate(F)};dupes=[(fm[key(W[t])],i) for i,t in enumerate(G) if key(W[t]) in fm];assert len(dupes)==1,dupes;fi,bi=dupes[0];assert np.max(np.abs(V[F[fi],2]))<1e-6,'Ground flap expected in local Z'
def indices(p,a):
 while len(binary)%4:binary.append(0)
 i=len(doc['bufferViews']);doc['bufferViews'].append({'buffer':0,'byteOffset':len(binary),'byteLength':a.astype('<u4').nbytes,'target':34963});binary.extend(a.astype('<u4').tobytes());p['indices']=len(doc['accessors']);doc['accessors'].append({'bufferView':i,'componentType':5125,'count':int(a.size),'type':'SCALAR'})
flap=copy.deepcopy(front);indices(flap,F[fi:fi+1]);indices(front,np.delete(F,fi,axis=0));indices(back,np.delete(G,bi,axis=0));mesh['primitives'].append(flap);doc['buffers'][0]['byteLength']=len(binary);j=json.dumps(doc,separators=(',',':')).encode();j+=b' '*(-len(j)%4);out=D/'candidate-v4';out.mkdir(exist_ok=False);p=out/'model.glb';p.write_bytes(struct.pack('<4sII',b'glTF',2,28+len(j)+len(binary))+struct.pack('<II',len(j),0x4e4f534a)+j+struct.pack('<II',len(binary),0x004e4942)+binary)
# Body closure welds coincident primitive boundaries, excluding intentional native ground apron/flap.
from collections import Counter
verts={};faces=[]
for ps,ts in [(V,np.delete(F,fi,axis=0)),(W,np.delete(G,bi,axis=0))]:
 for t in ts:faces.append([verts.setdefault(tuple(ps[k]),len(verts)) for k in t])
edges=Counter();dire=Counter()
for t in faces:
 for a,b in zip(t,t[1:]+t[:1]):edges[tuple(sorted((a,b)))]+=1;dire[(a,b)]+=1
closure={'boundary':sum(v==1 for v in edges.values()),'over2':sum(v>2 for v in edges.values()),'directed_dupes':sum(v>1 for v in dire.values())};assert closure==dict(boundary=0,over2=0,directed_dupes=0),closure
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();report={'status':'TOPOLOGY_REPAIR_SOURCE_TRIANGLES_UNCHANGED','baseline_sha256':sha(src),'model_sha256':sha(p),'removed_back_duplicate_index':bi,'native_triangle_moved_to_ground_primitive':fi,'native_triangle_local_positions':V[F[fi]].tolist(),'rock_body_closure':closure,'native_positions_uv_images_preserved':True,'note':'The duplicated opposite-facing triangle is a zero-height ground flap attached along one diagonal; its source-facing triangle remains exactly as a separate ground-art primitive. No source pixels or silhouette intentionally removed.'};(out/'repair.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
