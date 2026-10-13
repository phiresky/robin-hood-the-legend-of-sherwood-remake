"""Audit closed lobes and retained support at the required projection cosine floor."""
from pathlib import Path
from collections import defaultdict,Counter
import json,math,hashlib
import numpy as np
from PIL import Image
ROOT=Path(__file__).resolve().parents[4];BASE=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';OUT=BASE/'closed-lobes-source-audit-v19'
def geometry(spec,scale=1.01,nlat=32,nlon=64):
 vertices=[];faces=[];parts=[]
 for control in spec['controls']:
  a=np.array(control['start'],float);b=np.array(control['end'],float);mid=(a+b)/2
  if control['kind']=='ellipsoid':
   rx=control['half_width']*scale;ry=((b[1]-a[1])/2+.5)*scale;rz=max(control['half_depth'],rx,ry);v=[mid+[0,ry,0],mid-[0,ry,0]]
   for j in range(1,nlat):
    phi=math.pi*j/nlat
    for k in range(nlon):theta=2*math.pi*k/nlon;v.append(mid+[rx*math.sin(phi)*math.cos(theta),ry*math.cos(phi),rz*math.sin(phi)*math.sin(theta)])
   f=[]
   for k in range(nlon):f.extend([(0,2+(k+1)%nlon,2+k),(1,2+(nlat-2)*nlon+k,2+(nlat-2)*nlon+(k+1)%nlon)])
   for j in range(nlat-2):
    for k in range(nlon):u=2+j*nlon+k;w=2+j*nlon+(k+1)%nlon;f.extend([(u,w,w+nlon),(u,w+nlon,u+nlon)])
  else:
   direction=b-a;direction/=np.linalg.norm(direction);side=np.cross(direction,[0,0,1]);side/=np.linalg.norm(side);normal=np.cross(direction,side);v=[a,b]
   for p,r in zip([a,b],[control['half_width'],control.get('end_radius',control['half_width'])]):
    for k in range(32):theta=2*math.pi*k/32;v.append(p+r*(math.cos(theta)*side+math.sin(theta)*normal))
   f=[]
   for k in range(32):u=2+k;w=2+(k+1)%32;f.extend([(0,w,u),(1,u+32,w+32),(u,w,w+32),(u,w+32,u+32)])
  q=np.array(v);t=np.array(f);directed=defaultdict(list)
  for face in t:
   for u,w in zip(face,np.roll(face,-1)):directed[tuple(sorted((int(u),int(w))))].append((int(u),int(w)))
  assert all(len(edge)==2 and edge[0]==edge[1][::-1]for edge in directed.values())
  tr=q[t];volume=float(np.einsum('ij,ij->i',tr[:,0],np.cross(tr[:,1],tr[:,2])).sum()/6)
  if volume<0:t=t[:,[0,2,1]]
  parts.append(dict(name=control['name'],kind=control['kind'],first_face=len(faces),faces=len(t),vertices=len(q),closed=True,consistent_winding=True,volume=abs(volume)));faces.extend(t+len(vertices));vertices.extend(q)
 return np.array(vertices),np.array(faces),parts

def audit(q,faces,points):
 tri=q[faces];normal=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]);cos=normal[:,2]/np.linalg.norm(normal,axis=1);bins=defaultdict(list)
 for i,(lo,hi)in enumerate(zip(np.floor(tri[:,:,:2].min(1)).astype(int),np.floor(tri[:,:,:2].max(1)).astype(int))):
  for x in range(lo[0],hi[0]+1):
   for y in range(lo[1],hi[1]+1):bins[(x,y)].append(i)
 bad=[];missing=[];values=[]
 for point in points:
  ids=np.array(bins.get(tuple(np.floor(point).astype(int)),[]),int);t=tri[ids];u=t[:,1,:2]-t[:,0,:2];v=t[:,2,:2]-t[:,0,:2];w=point-t[:,0,:2];den=u[:,0]*v[:,1]-u[:,1]*v[:,0];ok=abs(den)>1e-12;a=np.divide(w[:,0]*v[:,1]-w[:,1]*v[:,0],den,out=np.zeros(len(t)),where=ok);b=np.divide(u[:,0]*w[:,1]-u[:,1]*w[:,0],den,out=np.zeros(len(t)),where=ok);inside=ok&(a>=-1e-9)&(b>=-1e-9)&(a+b<=1+1e-9)
  if not inside.any():missing.append(point.tolist());continue
  depth=t[:,0,2]+a*(t[:,1,2]-t[:,0,2])+b*(t[:,2,2]-t[:,0,2]);indices=np.flatnonzero(inside);hit=ids[indices[np.argmax(depth[inside])]];values.append(float(cos[hit]))
  if cos[hit]<.05:bad.append(dict(point=point.tolist(),face=int(hit),cosine=float(cos[hit])))
 return dict(source_pixels=len(points),covered=len(points)-len(missing),missing=missing,below_floor05=bad,minimum_source_cosine=min(values))

def main():
 OUT.mkdir(exist_ok=False);spec_path=BASE/'eight-clusters-v11/initial-spec.json';spec=json.loads(spec_path.read_text());source=BASE/'eight-clusters-v11/initial/material-diagnostic-v11/known-source.png';image=np.array(Image.open(source));yy,xx=np.where(image[:,:,3]>0);points=np.c_[xx+114.5,yy+114.5];q,t,parts=geometry(spec);report=audit(q,t,points);np.savez(OUT/'initial-art-depth-mesh.npz',vertices=q,triangles=t);report.update(status='GEOMETRY_SOURCE_FLOOR_PASS'if not report['missing']and not report['below_floor05']else 'HOLD_SOURCE_FLOOR',parts=parts,spec_sha256=hashlib.sha256(spec_path.read_bytes()).hexdigest(),source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),limits=['Separate closed lobes and support segments; intersecting parts are not one welded manifold.','Only geometry/source-center validation. Shape, material RGBA, attachment, all states and GPU remain unqualified.','Source-facing classification must retain required0.05floor.']);(OUT/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:v for k,v in report.items()if k!='parts'}))
if __name__=='__main__':main()
