"""Map existing bed triangles to inferred plank regions without changing geometry or UVs."""
import json,struct,hashlib,math
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
from PIL import Image,ImageDraw
ROOT=Path(__file__).resolve().parents[3];B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'bed-surface-partition-v1';O.mkdir(exist_ok=False);path=B/'box-texture-bake-v8/candidate.glb';raw=path.read_bytes();jn=struct.unpack_from('<I',raw,12)[0];doc=json.loads(raw[20:20+jn]);binary=raw[28+jn:];types={5126:'<f4',5125:'<u4',5123:'<u2',5121:'u1'};sizes={'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4,'MAT4':16}
def accessor(i):
 a=doc['accessors'][i];v=doc['bufferViews'][a['bufferView']];dt=np.dtype(types[a['componentType']]);n=sizes[a['type']];start=v.get('byteOffset',0)+a.get('byteOffset',0);stride=v.get('byteStride',n*dt.itemsize);return np.ndarray((a['count'],n),dtype=dt,buffer=binary,offset=start,strides=(stride,dt.itemsize)).copy()
def local(n):
 if 'matrix'in n:return np.array(n['matrix']).reshape(4,4).T
 m=np.eye(4);m[:3,:3]=Rotation.from_quat(n.get('rotation',[0,0,0,1])).as_matrix()@np.diag(n.get('scale',[1,1,1]));m[:3,3]=n.get('translation',[0,0,0]);return m
world={}
def walk(i,m):
 world[i]=m@local(doc['nodes'][i])
 for c in doc['nodes'][i].get('children',[]):walk(c,world[i])
for i in doc['scenes'][doc.get('scene',0)]['nodes']:walk(i,np.eye(4))
ni=next(i for i,n in enumerate(doc['nodes'])if n.get('name')=='Broken notched bed');primitive=doc['meshes'][doc['nodes'][ni]['mesh']]['primitives'][0];v=accessor(primitive['attributes']['POSITION']);f=accessor(primitive['indices']).reshape(-1,3);v=(np.column_stack((v,np.ones(len(v))))@world[ni].T)[:,:3];anchor=np.array(json.loads((B/'box-geometry-candidate-v1/manifest.json').read_text())['position']);v+=anchor;v=v[:,[0,2,1]];v[:,1]*=-1;center=v.mean(0);_,_,basis=np.linalg.svd(v-center,full_matrices=False)
if basis[0,0]<0:basis[0]*=-1
if basis[1,1]>0:basis[1]*=-1
coords=(v-center)@basis.T;lo=coords.min(0);hi=coords.max(0);centroids=coords[f].mean(1);cut=lo[0]+(hi[0]-lo[0])*59/147;lane=np.clip(((centroids[:,1]-lo[1])/(hi[1]-lo[1])*6).astype(int),0,5);role=np.where(centroids[:,0]<cut,0,1);labels=role*6+lane;rows=[]
for r in range(2):
 for k in range(6):
  ids=np.where(labels==r*6+k)[0];vv=v[np.unique(f[ids])];q=(vv-center)@basis.T;rows.append({'id':('forward'if r==0 else 'main')+f'-deck-lane-{k}','triangle_indices':ids.tolist(),'vertex_count':len(vv),'extent_in_terminal_basis':np.ptp(q,axis=0).tolist(),'initial_material_region':f'Forward deck plank {k}'if r==0 else f'Inferred longitudinal lane{k} within retained Cart bed','status':'INFERRED_SURFACE_REGION_NOT_CLOSED_PHYSICAL_FRAGMENT'})
colors=['#e88c78','#ddba73','#8bbf76','#70bbc7','#8b94d1','#c78bbc','#a35443','#9c7437','#4f8745','#3d8995','#555d99','#8d5382'];s=math.sin(math.radians(35));c=math.cos(math.radians(35));sheet=Image.new('RGB',(900,450),'#122337')
for panel,xy in enumerate([v[:,:2],np.column_stack((v[:,0],-v[:,1]*s-v[:,2]*c))]):
 low=xy.min(0);extent=np.ptp(xy,axis=0);scale=400/max(extent);plot=(xy-low)*scale+25;im=Image.new('RGB',(450,450),'#122337');d=ImageDraw.Draw(im)
 for i in np.argsort(v[f].mean(1)[:,2]):d.polygon([tuple(p)for p in plot[f[i]]],fill=colors[int(labels[i])])
 d.text((3,3),'World footprint'if panel==0 else'Native projection: inferred ownership regions',fill='white');sheet.paste(im,(panel*450,0))
sheet.save(O/'partition-diagram.png');(O/'mapping.json').write_text(json.dumps({'status':'PRIVATE_SURFACE_OWNERSHIP_HYPOTHESIS','source_sha256':hashlib.sha256(raw).hexdigest(),'mesh':'Broken notched bed','all_triangles_assigned_exactly_once':sum(len(x['triangle_indices'])for x in rows)==len(f),'triangle_count':len(f),'source_world_bounds':[v.min(0).tolist(),v.max(0).tolist()],'terminal_basis_world':basis.tolist(),'partition_rows':rows,'limits':['This partitions existing triangles by centroid, retaining every vertex, triangle and UV unchanged. It does not cut or cap physical boards.','Six lanes inferred from the new platform plank hypothesis; source artwork does not prove exact plank count or breaks.','Terminal basis widths and curved faces differ from initial wood; no rigid material correspondence claimed yet.','Needed next: source seam review, closed fragment construction and source-preserving endpoint union audit.']},indent=2)+'\n')
