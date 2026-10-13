from pathlib import Path
import json,struct,io,math
import numpy as np
from PIL import Image
B=Path(__file__).resolve().parent;ns={'__file__':str(B/'classify-rays.py')};exec((B/'classify-rays.py').read_text().split('rows=[]\nfor phase')[0],ns);oldg=ns['g'];oldacc=ns['acc'];O=B/'source-ownership-card-contact-v20';O.mkdir(exist_ok=True)
helper={};text=(B/'classify-coherent-v7-final-alpha.py').read_text();exec(text[text.index('def cut('):text.index('reports=[];')],{'np':np},helper);cut=helper['cut'];segment=helper['segment'];segment.__globals__['cut']=cut;texUV=helper['texUV']
def contact(a,b):
 ea=np.roll(a,-1,axis=0)-a;eb=np.roll(b,-1,axis=0)-b;na=np.cross(ea[0],ea[1]);nb=np.cross(eb[0],eb[1]);axes=np.vstack([na,nb,np.cross(ea[:,None,:],eb[None,:,:]).reshape(-1,3),np.cross(na,ea),np.cross(nb,eb)]);length=np.linalg.norm(axes,axis=1);axes=axes[length>1e-10]/length[length>1e-10,None];aa=a@axes.T;bb=b@axes.T;return bool(np.all(np.maximum(aa.min(0),bb.min(0))<=np.minimum(aa.max(0),bb.max(0))+1e-5))
reports=[]
for phase in range(8):
 raw=(B/f'source-ownership-v20/phase-{phase:02}.glb').read_bytes();n=struct.unpack_from('<I',raw,12)[0];g=json.loads(raw[20:20+n]);blob=raw[28+n:]
 def acc(i):
  a=g['accessors'][i];v=g['bufferViews'][a['bufferView']];return np.frombuffer(blob,dtype={5126:'<f4',5125:'<u4',5123:'<u2'}[a['componentType']],count=a['count']*{'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}[a['type']],offset=v.get('byteOffset',0)).reshape(a['count'],-1).astype(float)
 previous={}
 for ni,p,base,idx in ns['primitives']:
  pos=base+(oldacc(p['targets'][phase-1]['POSITION'])if ni==0 and phase else 0)
  for ti,t in enumerate(pos[idx]):previous[(p['material'],ti)]=t
 triangles=[];uvs=[];labels=[];images={};samplers={};materials={};changed=[]
 for ni,node in enumerate(g['nodes']):
  if 'mesh'not in node:continue
  for p in g['meshes'][node['mesh']]['primitives']:
   mi=p['material'];pos=acc(p['attributes']['POSITION'])+(acc(p['targets'][phase-1]['POSITION'])if ni==0 and phase else 0);idx=acc(p['indices']).astype(int).reshape(-1,3);m=g['materials'][mi];uv=acc(p['attributes']['TEXCOORD_'+str(m['pbrMetallicRoughness']['baseColorTexture'].get('texCoord',0))]);tex=g['textures'][m['pbrMetallicRoughness']['baseColorTexture']['index']];imref=g['images'][tex['source']];view=g['bufferViews'][imref['bufferView']];images[mi]=np.array(Image.open(io.BytesIO(blob[view.get('byteOffset',0):view.get('byteOffset',0)+view['byteLength']])).convert('RGBA'));samplers[mi]=g['samplers'][tex['sampler']];materials[mi]=m
   for ti,tri in enumerate(idx):
    label=(mi,ti);t=pos[tri]
    if mi==2 and ti in (3246,3247) and not np.array_equal(t,previous[label]):changed.append(len(triangles))
    triangles.append(t);uvs.append(uv[tri]);labels.append(label)
 triangles=np.array(triangles);uvs=np.array(uvs);lo=triangles.min(1);hi=triangles.max(1);seen=set();details=[];preexisting=0;attachments=0
 for i in changed:
  for j in np.flatnonzero(np.all((hi>=lo[i]-1e-5)&(lo<=hi[i]+1e-5),axis=1)):
   if i==j:continue
   pair=tuple(sorted((int(i),int(j))))
   if pair in seen:continue
   seen.add(pair);a,b=triangles[i],triangles[j]
   if not contact(a,b):continue
   la,lb=labels[i],labels[j]
   if la in previous and lb in previous and contact(previous[la],previous[lb]):preexisting+=1;continue
   shared=sum(any(np.linalg.norm(va-vb)<1e-8 for vb in b)for va in a)
   if shared>=2:attachments+=1;continue
   line,kind=segment(a,b);r={'a':la,'b':lb,'kind':kind}
   if line is not None:
    spans=[texUV(a,uvs[i],line),texUV(b,uvs[j],line)];breaks=[0.,1.]
    for uv,mi in zip(spans,[la[0],lb[0]]):
     im=images[mi];coords=uv*[im.shape[1],im.shape[0]]
     for axis in range(2):
      start,end=coords[:,axis]
      if abs(end-start)>1e-12:breaks.extend(((np.arange(math.floor(min(start,end))+1,math.ceil(max(start,end)))-start)/(end-start)).tolist())
    breaks=np.unique(np.clip(breaks,0,1));mid=(breaks[:-1]+breaks[1:])/2;opaque=[]
    for uv,mi in zip(spans,[la[0],lb[0]]):
     im=images[mi];size=np.array([im.shape[1],im.shape[0]]);xy=np.floor((uv[0]+mid[:,None]*(uv[1]-uv[0]))*size).astype(int)
     for axis,key in enumerate(['wrapS','wrapT']):xy[:,axis]=np.clip(xy[:,axis],0,size[axis]-1)if samplers[mi].get(key,10497)==33071 else xy[:,axis]%size[axis]
     opaque.append(im[xy[:,1],xy[:,0],3]>=128 if materials[mi].get('alphaMode')=='MASK'else np.ones(len(mid),bool))
    r['opaque_overlap']=float(np.sum(np.diff(breaks)[opaque[0]&opaque[1]])*np.linalg.norm(line[1]-line[0]))
   details.append(r)
 row={'phase':phase,'tested_pairs':len(seen),'preexisting_contacts':preexisting,'shared_edge_attachments':attachments,'new_contacts':len(details),'opaque_over_1e_minus5':sum(d.get('opaque_overlap',0)>1e-5 for d in details),'max_opaque_overlap':max((d.get('opaque_overlap',0)for d in details),default=0),'unresolved':sum('opaque_overlap'not in d for d in details),'details':details};reports.append(row);(O/f'phase-{phase:02}.json').write_text(json.dumps(row,indent=2)+'\n');print({k:v for k,v in row.items()if k!='details'},flush=True)
(O/'report.json').write_text(json.dumps({'status':'CPU_CONTACT_DIAGNOSTIC_REQUIRES_REVIEW','unique_phases':reports,'limits':'Shared exact edges classified attachment; coplanar or tolerance-only nonattached contacts remain explicit. Positive opaque overlaps are recorded, not waived.'},indent=2)+'\n')
