"""Fit supported early cord width with unchanged native depth and endpoint poses."""
import argparse, json, struct, hashlib, sys
from pathlib import Path
import numpy as np
from PIL import Image
p=argparse.ArgumentParser(); p.add_argument("base",type=Path); a=p.parse_args(); B=a.base
OUT=B/"motion-candidate-v66"; OUT.mkdir(exist_ok=False)
sys.path.insert(0,str(B)); from native_pose_v62 import NativePose
S=np.sin(np.deg2rad(35)); C=np.cos(np.deg2rad(35))
sources=json.loads((B/"source-frames.json").read_text()); reports=[]
for key in ["piege01e","piege01i"]:
 path=B/"motion-candidate-v65/transition"/(key+".glb"); m=NativePose(path); g=m.g; blob=bytearray(m.blob); changes=[]
 def add(v):
  v=np.asarray(v,dtype="<f4"); blob.extend(b"\0"*((-len(blob))%4)); k=len(g["bufferViews"]);g["bufferViews"].append(dict(buffer=0,byteOffset=len(blob),byteLength=v.nbytes));blob.extend(v.tobytes());i=len(g["accessors"]);g["accessors"].append(dict(bufferView=k,componentType=5126,count=len(v),type="VEC3",min=v.min(0).tolist(),max=v.max(0).tolist()));return i
 src=next(r for r in sources if r["family"]==key)
 for no in g["nodes"]:
  if no.get("name") not in ["Empty bag hanging cord","Bag hanging cord"]:continue
  assert not any(k in no for k in ["matrix","rotation","translation","scale"])
  for pr in g["meshes"][no["mesh"]]["primitives"]:
   base=m.read(pr["attributes"]["POSITION"]).astype(float); faces=m.read(pr["indices"]).reshape(-1,3).astype(int)
   edges=np.unique(np.sort(np.concatenate([faces[:,[0,1]],faces[:,[1,2]],faces[:,[2,0]]]),axis=1),axis=0)
   for j in [1,2]:
    f=next(f for f in src["frames"] if f["state"]=="transition" and f["frame"]==j); rgba=np.array(Image.open(f["source"]).convert("RGBA"));x0,y0,w,h=f["bbox"]
    v=base+m.read(pr["targets"][j]["POSITION"]); sy=v[:,2]*S-v[:,1]*C; xy=np.column_stack([v[:,0],sy]);aa=xy[edges[:,0]];bb=xy[edges[:,1]];dy=bb[:,1]-aa[:,1];valid=abs(dy)>1e-8;aa=aa[valid];bb=bb[valid];dy=dy[valid]; nv=v.copy();modified=0
    for vi,y in enumerate(sy):
     # Preserve the mesh's top and bottom attachment neighborhoods.
     if y<sy.min()+3 or y>sy.max()-3:continue
     row=int(np.floor(y-y0))
     if not 0<=row<h:continue
     t=(y-aa[:,1])/dy; keep=(t>=0)&(t<=1)
     if not keep.any():continue
     xx=aa[keep,0]+t[keep]*(bb[keep,0]-aa[keep,0]);lo=xx.min();hi=xx.max();center=(lo+hi)/2
     if hi-lo<.05:continue
     pixels=np.flatnonzero(rgba[row,:,3]>0)+x0
     # Only observed narrow cord pixels close to the saved receiver.
     pixels=pixels[abs(pixels+.5-center)<4]
     if not 1<=len(pixels)<=7:continue
     targetlo=pixels.min()-.15;targethi=pixels.max()+1.15
     scale=min(3.0,max(1.0,(targethi-targetlo)/(hi-lo)))
     midpoint=(targetlo+targethi)/2
     nv[vi,0]=midpoint+(v[vi,0]-center)*scale;modified+=1
    pr["targets"][j]["POSITION"]=add(nv-base)
    if "NORMAL"in pr["attributes"]:
     tr=nv[faces];norm=np.zeros_like(nv);cross=np.cross(tr[:,1]-tr[:,0],tr[:,2]-tr[:,0])
     for k in range(3):np.add.at(norm,faces[:,k],cross)
     norm/=np.maximum(np.linalg.norm(norm,axis=1)[:,None],1e-12);pr["targets"][j]["NORMAL"]=add(norm-m.read(pr["attributes"]["NORMAL"]))
    changes.append(dict(node=no["name"],frame=j,modified_vertices=modified,max_displacement=float(abs(nv-v).max()),native_depth_unchanged=True))
 g["buffers"][0]["byteLength"]=len(blob);js=json.dumps(g,separators=(",",":")).encode();js+=b" "*((-len(js))%4);blob+=b"\0"*((-len(blob))%4);out=OUT/(key+".glb");out.write_bytes(struct.pack("<III",0x46546c67,2,28+len(js)+len(blob))+struct.pack("<II",len(js),0x4e4f534a)+js+struct.pack("<II",len(blob),0x004e4942)+blob)
 reports.append(dict(family=key,input_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),path=str(out),sha256=hashlib.sha256(out.read_bytes()).hexdigest(),changes=changes))
(OUT/"report.json").write_text(json.dumps(dict(status="PRIVATE_CORD_CANDIDATE_REQUIRES_SOURCE_AND_CONTACT_AUDIT",models=reports),indent=2)+"\n");print(reports)
