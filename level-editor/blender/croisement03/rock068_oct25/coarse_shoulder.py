"""Independent hidden surface triangulation and nonuniform boundary correspondence diagnostic."""
from pathlib import Path
import json
P=Path(__file__).resolve().parent
s=(P/'quality_mesh.py').read_text().replace("'vector-quality-v10'","'coarse-rear-v12'")
s=s.replace("contours=json.loads((O/'contours.json').read_text());reports=[]", "contours=json.loads((D/'vector-simple-v11/contours.json').read_text());coarse=json.loads((O/'proposed-rear-contours.json').read_text());reports=[]")
s=s.replace('for group in groups:','for group_number,group in enumerate(groups):')
a=s.index('  # Rear plane');b=s.index('  offset=len(allpos)',a)
s=s[:a]+'''  q=np.array(coarse[name][group_number]['rear_loop']);rp,rt,rquality=triangulate([q]);rp=np.asarray(rp);rh=np.asarray(interp(rp));bad=~np.isfinite(rh);rh[bad]=nearest(rp[bad]);rh=np.maximum(rh,0)
  if name=='building-068':
   desc=json.loads((D/'canonical-context/3d-assets/croisement03/croisement03-group-068/asset.json').read_text());part=next(t for t in desc['parts'] if t['node']==name);poly=np.array([[t['x']+239,t['y']+860.3646545265691] for t in part['obstacle_local_game']['points']]);rear=[]
   for xx,yy in rp:
    xx=np.clip(xx,poly[:,0].min()+1e-4,poly[:,0].max()-1e-4);cross=[]
    for aa,bb in zip(poly,np.roll(poly,-1,axis=0)):
     if abs(aa[0]-bb[0])<1e-8:continue
     t=(xx-aa[0])/(bb[0]-aa[0])
     if 0<=t<=1:cross.append(aa[1]+t*(bb[1]-aa[1]))
    rear.append(max(0,(min(cross)+20-yy)/1.3))
   back=np.maximum(0,np.minimum(rear,rh*.995)-2.0)
  else:back=np.zeros(len(rp))
  def pos(xy,height):return np.c_[xy[:,0]-239,1500-(xy[:,1]+height)/S,height/C]
  positions=np.vstack([pos(p,h),pos(rp,back)]);tex=np.c_[np.vstack([p,rp]),np.ones(len(p)+len(rp))]@affine;n=len(p);f=tri.copy();bb=rt[:,::-1]+n
  aa,ab,ac=positions[f[0]];flip=np.dot(np.cross(ab-aa,ac-aa),np.array([0,-S,C]))<0
  if flip:f=f[:,::-1];bb=bb[:,::-1]
  def boundary(faces):
   counts={}
   for t in faces:
    for aa,ab in zip(t,np.roll(t,-1)):counts.setdefault(tuple(sorted((int(aa),int(ab)))),[]).append((int(aa),int(ab)))
   return [e[0] for e in counts.values() if len(e)==1]
  front_edges=boundary(f);rear_edges=boundary(bb)
  original=group[0];cum=np.r_[0,np.cumsum(np.linalg.norm(np.roll(original,-1,axis=0)-original,axis=1))];total=cum[-1]
  qparam=np.array([cum[np.argmin(np.linalg.norm(original-x,axis=1))] for x in q])
  def parameters(points,edges,loop,params):
   out=[]
   for index in sorted(set(x for e in edges for x in e)):
    point=points[index];best=None
    for k,(aa,ab) in enumerate(zip(loop,np.roll(loop,-1,axis=0))):
     vv=ab-aa;t=np.clip(np.dot(point-aa,vv)/np.dot(vv,vv),0,1);dist=np.linalg.norm(point-aa-t*vv)
     begin=params[k];end=params[(k+1)%len(params)];end+=total if end<=begin else 0
     entry=(dist,(begin+t*(end-begin))%total)
     if best is None or entry[0]<best[0]:best=entry
    assert best[0]<1e-5,(index,best)
    out.append((best[1],index))
   return sorted(out)
  fr=parameters(p,front_edges,original,cum[:-1]);br=parameters(rp,[(aa-n,ab-n) for aa,ab in rear_edges],q,qparam)
  shoulder={};shoulder_pos=[];shoulder_uv=[]
  qh=np.asarray(interp(q));bad=~np.isfinite(qh);qh[bad]=nearest(q[bad]);qh=np.maximum(qh-2,0)
  # Use continuous coarse edge heights rather than copying the dense observed boundary.
  for k,(aa,ab) in enumerate(zip(q,np.roll(q,-1,axis=0))):
   tt=np.linspace(0,1,101);sample=aa[None,:]+tt[:,None]*(ab-aa);limit=np.asarray(interp(sample));bad=~np.isfinite(limit);limit[bad]=nearest(sample[bad]);line=qh[k]*(1-tt)+qh[(k+1)%len(q)]*tt;excess=max(0,float(np.max(line-limit+0.5)));qh[k]=max(0,qh[k]-excess);qh[(k+1)%len(q)]=max(0,qh[(k+1)%len(q)]-excess)
  for _,ri in br:
   point=rp[ri];best=None
   for k,(aa,ab) in enumerate(zip(q,np.roll(q,-1,axis=0))):
    vv=ab-aa;t=np.clip(np.dot(point-aa,vv)/np.dot(vv,vv),0,1);dist=np.linalg.norm(point-aa-t*vv)
    if best is None or dist<best[0]:best=(dist,k,t)
   _,k,t=best;height=max(back[ri],qh[k]*(1-t)+qh[(k+1)%len(q)]*t);shoulder[ri+n]=len(positions)+len(shoulder_pos);shoulder_pos.extend(pos(point[None,:],np.array([height])));shoulder_uv.append(np.r_[point,1]@affine)
  positions=np.vstack([positions,shoulder_pos]);tex=np.vstack([tex,shoulder_uv])
  i=j=0;sides=[]
  while i<len(fr) or j<len(br):
   fa=fr[i%len(fr)][1];ra=shoulder[br[j%len(br)][1]+n]
   ft=fr[(i+1)%len(fr)][0]+(total if i+1>=len(fr) else 0);bt=br[(j+1)%len(br)][0]+(total if j+1>=len(br) else 0)
   if i<len(fr) and (j==len(br) or ft<=bt):
    fb=fr[(i+1)%len(fr)][1];sides.append([fb,fa,ra]);i+=1
   else:
    rb=shoulder[br[(j+1)%len(br)][1]+n];sides.append([fa,ra,rb]);j+=1
  for k,(_,ri) in enumerate(br):
   ra=ri+n;rb=br[(k+1)%len(br)][1]+n;sa=shoulder[ra];sb=shoulder[rb];sides.extend([[sb,sa,ra],[sb,ra,rb]])
  # Align closures with the actual oriented source boundary.
  edge_set=set(front_edges)
  if (fr[0][1],fr[1][1]) not in edge_set:sides=[t[::-1] for t in sides]
''' +s[b:]
s=s.replace("'UNREVIEWED_VECTOR_BOUNDARY_DIAGNOSTIC'","'UNREVIEWED_INDEPENDENT_REAR_DIAGNOSTIC'")
exec(compile(s,str(P/'quality_mesh.py'),'exec'),{'__file__':str(P/'quality_mesh.py'),'__name__':'__main__'})
