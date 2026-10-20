"""Check first visible box triangles at every protected native pixel center."""
import hashlib,io,json,math,struct
from pathlib import Path
import numpy as np
from PIL import Image
ROOT=Path(__file__).resolve().parents[3];BASE=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';OUT=BASE/'box-texture-bake-v7';raw=(OUT/'candidate.glb').read_bytes();size=struct.unpack_from('<I',raw,12)[0];d=json.loads(raw[20:20+size]);binary=raw[28+size:]
def accessor(i):
 a=d['accessors'][i];v=d['bufferViews'][a['bufferView']];dtype={5126:'<f4',5125:'<u4',5123:'<u2'}[a['componentType']];n={'SCALAR':1,'VEC2':2,'VEC3':3}[a['type']];return np.frombuffer(binary,dtype=dtype,count=a['count']*n,offset=v.get('byteOffset',0)+a.get('byteOffset',0)).reshape(-1,n)
node=next(n for n in d['nodes']if n.get('name')=='Detached finite box');p=d['meshes'][node['mesh']]['primitives'][0];vertices=accessor(p['attributes']['POSITION']).astype(float);texcoord=d['materials'][p['material']]['pbrMetallicRoughness']['baseColorTexture'].get('texCoord',0);uv=accessor(p['attributes'][f'TEXCOORD_{texcoord}']).astype(float);triangles=accessor(p['indices']).reshape(-1,3);source=np.array(Image.open(BASE/'box-texture-input-v1/source-domain.png').convert('RGBA'));atlas=np.array(Image.open(OUT/'box-atlas.png').convert('RGBA'));contract=json.loads((ROOT/'level-editor/library/mission-states/croisement02/contracts/Emb09_FoB_JMS-north-cart.json').read_text());e=next(x for x in contract['native']['elements']if x['id']=='target17');f=e['frames'][99];origin=np.array(e['display_position'])+f['offset'];s=math.sin(math.radians(35));c=math.cos(math.radians(35));projected=np.column_stack((vertices[:,0],vertices[:,2]*s-vertices[:,1]*c))-origin;depth=vertices[:,1]*s+vertices[:,2]*c;missing=[];errors=[];samples=[]
for y,x in zip(*np.where(source[:,:,3]>0)):
 hits=[]
 for ti,ids in enumerate(triangles):
  q=projected[ids];m=np.column_stack((q[1]-q[0],q[2]-q[0]));det=np.linalg.det(m)
  if abs(det)<1e-12:continue
  b=np.linalg.solve(m,np.array([x+.5,y+.5])-q[0]);weights=np.array([1-b.sum(),*b])
  if weights.min() < -1e-9:continue
  hits.append((weights@depth[ids],ti,weights@uv[ids]))
 if not hits:missing.append([int(x),int(y)]);continue
 _,ti,tuv=max(hits,key=lambda x:x[0]);tx=min(511,max(0,int(tuv[0]*512)));ty=min(383,max(0,int(tuv[1]*384)));got=atlas[ty,tx];expected=source[y,x];samples.append({'source':[int(x),int(y)],'triangle':ti,'atlas':[tx,ty]})
 if not np.array_equal(got,expected):errors.append({'source':[int(x),int(y)],'triangle':ti,'atlas':[tx,ty],'actual':got.tolist(),'expected':expected.tolist()})
report={'status':'PASS'if not errors and len(samples)==642 and len(missing)==19 else 'FAIL','protected_domain':661,'first_hit_centers':len(samples),'outside_geometry':missing,'rgba_errors':errors,'samples':samples,'glb_sha256':hashlib.sha256(raw).hexdigest(),'limits':['Source pixel centers outside physical geometry remain explicitly excluded; no expanded geometry.','All front-facing triangles participate including grazing side, unlike earlier normal cosine filter.']};(OUT/'native-pixel-proof.json').write_text(json.dumps(report,indent=2)+'\n');print({k:v for k,v in report.items()if k not in ['samples','outside_geometry','rgba_errors']});print('errors',len(errors));assert report['status']=='PASS'
