"""Check nonadjacent triangle crossings on rock69 using separating axes, including coplanar axes."""
from pathlib import Path
import sys,json,numpy as np
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';D=B/'rock068-repair-oct25-v1';O=D/sys.argv[1];sys.path.insert(0,str(B/'mission-families-oct23-v2/tools'));import glbio
d,b=glbio.load(O/'model.glb');mesh=next(m for m in d['meshes'] if m['name']=='building-069');positions=[];faces=[]
for p in mesh['primitives']:
 v=glbio.accessor(d,b,p['attributes']['POSITION']);f=glbio.accessor(d,b,p['indices']).reshape(-1,3);faces.extend(f+len(positions));positions.extend(v)
v=np.array(positions);_,ids,inv=np.unique(np.round(v,6),axis=0,return_index=True,return_inverse=True);v=v[ids];f=inv[np.array(faces)];t=v[f];lo=t.min(1);hi=t.max(1);order=np.argsort(lo[:,0]);pairs=[]
for ii,i in enumerate(order):
 jj=order[ii+1:];jj=jj[lo[jj,0]<=hi[i,0]+1e-8];jj=jj[np.all(lo[jj]<=hi[i]+1e-8,axis=1)&np.all(hi[jj]>=lo[i]-1e-8,axis=1)];jj=jj[~np.any(f[jj,:,None]==f[i][None,None,:],axis=(1,2))];pairs.extend((int(i),int(j)) for j in jj)
hits=[];proper=[];contacts=[]
for i,j in pairs:
 a,b=t[i],t[j];ea=np.roll(a,-1,axis=0)-a;eb=np.roll(b,-1,axis=0)-b;na=np.cross(ea[0],ea[1]);nb=np.cross(eb[0],eb[1]);axes=np.vstack([na,nb,np.cross(ea[:,None,:],eb[None,:,:]).reshape(-1,3),np.cross(na,ea),np.cross(nb,eb)]);length=np.linalg.norm(axes,axis=1);axes=axes[length>1e-8]/length[length>1e-8,None];pa=a@axes.T;pb=b@axes.T;overlap=np.minimum(pa.max(0),pb.max(0))-np.maximum(pa.min(0),pb.min(0));
 if np.all(overlap>=-1e-7):
  hits.append([i,j]);da=(b-a[0])@na/max(np.linalg.norm(na),1e-12);db=(a-b[0])@nb/max(np.linalg.norm(nb),1e-12)
  if da.min()<-1e-6 and da.max()>1e-6 and db.min()<-1e-6 and db.max()>1e-6:proper.append([i,j])
  else:contacts.append({'triangles':[i,j],'plane_ranges':[float(da.min()),float(da.max()),float(db.min()),float(db.max())]})
report={'node':'building-069','triangles':len(f),'nonadjacent_AABB_pairs':len(pairs),'intersecting_or_touching_nonadjacent_pairs':hits,'proper_transverse_crossings':proper,'contact_or_coplanar_candidates':contacts,'scope':'Shared-vertex triangle pairs excluded; includes coplanar separating axes. Contact candidates need inspection before claiming crossings.'};(O/'rock069-intersections.json').write_text(json.dumps(report,indent=2)+'\n');print({k:v for k,v in report.items() if k!='intersecting_or_touching_nonadjacent_pairs'},'hits',len(hits),'proper',len(proper))
