"""Compare an inferred body against every unchanged opaque native source pixel."""
from pathlib import Path
from collections import defaultdict
import json,sys,numpy as np
from PIL import Image
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';OUT=B/(sys.argv[1] if len(sys.argv)>1 else 'foliage-group-initial-prototype-v7');data=np.load(OUT/'solid-mesh.npz');v=data['art_depth_vertices'];faces=data['triangles'];tri=v[faces];lo=np.floor(tri[:,:,:2].min(1)).astype(int);hi=np.floor(tri[:,:,:2].max(1)).astype(int);bins=defaultdict(list)
for i,(a,b)in enumerate(zip(lo,hi)):
 for x in range(a[0],b[0]+1):
  for y in range(a[1],b[1]+1):bins[(x,y)].append(i)
q=json.loads((B/'qualification.json').read_text())['rows'][0];frame=q['art']['states']['initial']['frames'][0];raw=np.asarray(Image.open(B/'downstream'/frame['image']['path']).convert('RGBA'));rgb=raw[:,:,:3].astype(np.uint16);key=((rgb[:,:,0]>>3)<<11)|((rgb[:,:,1]>>2)<<5)|(rgb[:,:,2]>>3);known=(raw[:,:,3]>0)&(key!=0x7c0)&(key!=31);assert int(known.sum())==frame['body_pixels'];missing=[];hits=[]
for y,x in np.argwhere(known):
 point=np.array([x+frame['top_left'][0]+.5,y+frame['top_left'][1]+.5]);ids=np.array(bins.get(tuple(np.floor(point).astype(int)),[]),int);t=tri[ids];u=t[:,1,:2]-t[:,0,:2];w=t[:,2,:2]-t[:,0,:2];z=point-t[:,0,:2];den=u[:,0]*w[:,1]-u[:,1]*w[:,0];ok=abs(den)>1e-12;a=np.divide(z[:,0]*w[:,1]-z[:,1]*w[:,0],den,out=np.zeros(len(t)),where=ok);b=np.divide(u[:,0]*z[:,1]-u[:,1]*z[:,0],den,out=np.zeros(len(t)),where=ok);inside=ok&(a>=-1e-9)&(b>=-1e-9)&(a+b<=1+1e-9)
 (hits if inside.any()else missing).append(point.tolist())
report=dict(status='SOURCE_COVERAGE_HOLD'if missing else'ALL_INITIAL_SOURCE_CENTERS_HAVE_PHYSICAL_GEOMETRY',source_pixels=int(known.sum()),covered=len(hits),missing=len(missing),missing_positions=missing,limits=['Geometry coverage only; material alpha, color, native source order and other three poses are not yet qualified.','Native source artwork and pixel coordinates unchanged.']);(OUT/'native-center-coverage.json').write_text(json.dumps(report,indent=2)+'\n');print({k:v for k,v in report.items()if k!='missing_positions'})
