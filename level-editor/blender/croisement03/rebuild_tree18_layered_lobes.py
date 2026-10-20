"""Construct eight continuous rounded branch-centered crown volumes."""
import argparse, hashlib, json, math, struct
from pathlib import Path
import numpy as np
from scipy.ndimage import gaussian_filter, map_coordinates
p=argparse.ArgumentParser();p.add_argument('model',type=Path);p.add_argument('field',type=Path);p.add_argument('output',type=Path);a=p.parse_args()
r=a.model.read_bytes();n=struct.unpack_from('<I',r,12)[0];d=json.loads(r[20:20+n]);blob=bytearray(r[28+n:]);oldlen=len(blob)
node=next(x for x in d['nodes']if x.get('name')=='coherent-inferred-interior-UNKNOWN');prim=d['meshes'][node['mesh']]['primitives'][0]
def arr(index,cols):
 ac=d['accessors'][index];v=d['bufferViews'][ac['bufferView']];return np.ndarray((ac['count'],cols),dtype='<f4',buffer=blob,offset=v.get('byteOffset',0)+ac.get('byteOffset',0),strides=(v.get('byteStride',4*cols),4)).copy()
old=arr(prim['attributes']['POSITION'],3);old_uv=arr(prim['attributes']['TEXCOORD_0'],2)
field=json.loads(a.field.read_text());source=field['clusters'];centers=np.array([x['center']for x in source]);radii=np.array([x['radii']for x in source]);s,c=math.sin(math.radians(35)),math.cos(math.radians(35));ray=np.array([0,-c,s]);rng=np.random.default_rng(18032026)
unit=np.array([[1,0,0],[-1,0,0],[0,1,0],[0,-1,0],[0,0,1],[0,0,-1]]);tri=np.array([[0,2,4],[2,1,4],[1,3,4],[3,0,4],[2,0,5],[1,2,5],[3,1,5],[0,3,5]])
# Keep source-front depth authority unchanged; only hidden compact leaf masses differ.
gx=np.arange(180.,650.);gy=np.arange(120.,510.);xx,yy=np.meshgrid(gx,gy);base=np.stack([xx.ravel(),np.zeros(xx.size),-yy.ravel()/c],1);dep=np.full(len(base),-np.inf);fallback=np.zeros(len(base));closest=np.full(len(base),np.inf)
for center,rad in zip(centers,radii):
 v=(base-center)/rad;dr=ray/rad;aa=dr@dr;bb=2*(v@dr);cc=(v*v).sum(1)-1;disc=bb*bb-4*aa*cc;hit=disc>=0;near=cc-bb*bb/(4*aa);better=near<closest;fallback[better]=-bb[better]/(2*aa);closest=np.minimum(closest,near);dep[hit]=np.maximum(dep[hit],(-bb[hit]+np.sqrt(disc[hit]))/(2*aa))
dep[~np.isfinite(dep)]=fallback[~np.isfinite(dep)];depth=gaussian_filter(dep.reshape(xx.shape),sigma=20.,mode='nearest')
verts=[];faces=[];cluster_evidence=[]
major=[row for row in source if row['kind']=='source-support-crown']
for row in [dict(item,stage=stage) for item in major for stage in range(3)]:
 tip=np.array(row['center'],float);stage=row['stage'];center=tip+np.array([0,105*stage,[0,8,-5][stage]]);rad=np.array([row['radii'][0]*.9,72,row['radii'][2]*.85]);count=24;rings=14;vv=[center+np.array([0,0,rad[2]])]
 for ring in range(1,rings):
  phi=math.pi*ring/rings
  for sector in range(count):
   theta=2*math.pi*sector/count;direction=np.array([math.sin(phi)*math.cos(theta),math.sin(phi)*math.sin(theta),math.cos(phi)]);variation=1+.065*math.sin(3*theta+row['support']*.7)*math.sin(phi)**2+.035*math.cos(5*phi+theta)
   vv.append(center+direction*rad*variation)
 vv.append(center-np.array([0,0,rad[2]]));vv=np.asarray(vv);tt=[]
 for sector in range(count):tt.append([0,1+sector,1+(sector+1)%count])
 for ring in range(rings-2):
  for sector in range(count):
   x=1+ring*count+sector;y=1+ring*count+(sector+1)%count;tt.extend([[x,x+count,y],[y,x+count,y+count]])
 last=len(vv)-1;start_last=1+(rings-2)*count
 for sector in range(count):tt.append([last,start_last+(sector+1)%count,start_last+sector])
 # Winding is checked geometrically before source-depth constraints.
 tt=np.asarray(tt);volume=np.sum(np.einsum('ij,ij->i',vv[tt[:,0]],np.cross(vv[tt[:,1]],vv[tt[:,2]])))/6
 if volume<0:tt=tt[:,::-1]
 xy=np.stack([vv[:,0],-s*vv[:,1]-c*vv[:,2]],1);b=np.stack([xy[:,0],np.zeros(len(vv)),-xy[:,1]/c],1);dv=(vv-b)@ray;cap=map_coordinates(depth,np.stack([xy[:,1]-gy[0],xy[:,0]-gx[0]]),order=1,mode='nearest')-6;vv-=np.maximum(dv-cap,0)[:,None]*ray
 volume=np.sum(np.einsum('ij,ij->i',vv[tt[:,0]],np.cross(vv[tt[:,1]],vv[tt[:,2]])))/6;assert volume>0
 start=len(verts);verts.extend(np.stack([vv[:,0]-437,vv[:,2],-vv[:,1]-869],1));faces.extend(tt+start)
 cluster_evidence.append({'support':row['support'],'stage':stage,'connected_to':'wood-support' if stage==0 else f'preceding lobe {stage-1}','center':center.tolist(),'radii':rad.tolist(),'closed_signed_volume':float(volume),'support_tip_inside_uncapped_lobe':bool(np.sum(((tip-center)/rad)**2)<1)})
start=len(verts);verts=np.vstack([np.asarray(verts),old[-48:]]).astype('<f4');faces.extend(np.concatenate([tri+start+i for i in range(0,48,6)]));uv=np.stack([(verts[:,0]+437)/1408,(s*(verts[:,2]+869)-c*verts[:,1])/960],1).astype('<f4');uv[-48:]=old_uv[-48:];faces=np.asarray(faces,dtype='<u4').reshape(-1)
def add(values,kind,component):
 blob.extend(b'\0'*(-len(blob)%4));off=len(blob);blob.extend(values.tobytes());bv=len(d['bufferViews']);d['bufferViews'].append({'buffer':0,'byteOffset':off,'byteLength':values.nbytes});ai=len(d['accessors']);ac={'bufferView':bv,'componentType':component,'count':len(values),'type':kind}
 if kind=='VEC3':ac.update(min=values.min(0).tolist(),max=values.max(0).tolist())
 d['accessors'].append(ac);return ai
prim['attributes']={'POSITION':add(verts,'VEC3',5126),'TEXCOORD_0':add(uv,'VEC2',5126)};prim['indices']=add(faces,'SCALAR',5125);d['buffers'][0]['byteLength']=len(blob);enc=json.dumps(d,separators=(',',':')).encode();enc+=b' '*(-len(enc)%4);blob.extend(b'\0'*(-len(blob)%4));a.output.mkdir(parents=True,exist_ok=False);target=a.output/'model.glb';target.write_bytes(struct.pack('<III',0x46546c67,2,28+len(enc)+len(blob))+struct.pack('<II',len(enc),0x4e4f534a)+enc+struct.pack('<II',len(blob),0x004e4942)+blob);assert blob[:oldlen]==r[28+n:]
(a.output/'receipt.json').write_text(json.dumps({'status':'PRIVATE_BRANCH_LOBE_REINTERPRETATION','model_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'input_sha256':hashlib.sha256(r).hexdigest(),'source_fronts_wood_materials_images_animations_unchanged':True,'eight_terminal_contact_masses_unchanged':True,'continuous_crown_lobes':len(cluster_evidence),'clusters':cluster_evidence,'rationale':'Voxels and disconnected compact solids were rejected in saved review. Use three overlapping rounded lobes along each of eight supported branches, following permitted Leicester layered construction while retaining full rear depth; avoid long stretched capsules.','limits':['Inferred arrangement, not new source evidence.','Native source first-hit/alpha, full depth, support and saved views must pass before review.']},indent=2)+'\n')
