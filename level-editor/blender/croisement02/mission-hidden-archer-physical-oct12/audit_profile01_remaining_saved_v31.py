"""Verify saved triangle geometry, source UVs and explicit culling/alpha policy."""
from pathlib import Path
import sys,json,io,math,hashlib
import numpy as np
from PIL import Image
from scipy.spatial import cKDTree
sys.path.insert(0,str(Path(__file__).resolve().parent))
from build_retained_receiver_leaf_proof import load,arr
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';phase=sys.argv[1];OUT=B/'remaining-state-geometry-v31'/phase/'saved';frame=next(r['frame'] for r in json.loads((B/'four-reference-state-inputs-v26/inputs.json').read_text())['rows'] if r['phase']==phase);ox,oy=np.array(frame['top_left'])-1;sw,sh=np.array(frame['size'])+2;path=OUT/'model.glb';d,z=load(path);original=np.load(OUT.parent/'art-depth-mesh.npz');expected=original['vertices'][original['triangles']];lookup=cKDTree(expected.mean(axis=1));s,c=math.sin(math.radians(35)),math.cos(math.radians(35));alltri=[];source_uv_errors=[];source_cosines=[]
for mesh in d['meshes']:
 for primitive in mesh['primitives']:
  assert 'indices' not in primitive
  g=arr(d,z,primitive['attributes']['POSITION']);bl=np.c_[g[:,0],-g[:,2],g[:,1]];q=np.c_[bl[:,0],-s*bl[:,1]-c*bl[:,2],-c*bl[:,1]+s*bl[:,2]];tri=q.reshape(-1,3,3)[:,::-1];alltri.extend(tri);material=d['materials'][primitive['material']];assert material['doubleSided'] is False
  if material['name']=='Exact native source projection':
   uv=arr(d,z,primitive['attributes']['TEXCOORD_0']);source_uv_errors.extend(np.abs(uv-np.c_[(q[:,0]-ox)/sw,(q[:,1]-oy)/sh]).max(axis=1));normal=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]);source_cosines.extend(normal[:,2]/np.linalg.norm(normal,axis=1));assert material['alphaMode']=='MASK' and material['alphaCutoff']==.5 and 'KHR_materials_unlit' in material['extensions'];image=d['images'][d['textures'][material['pbrMetallicRoughness']['baseColorTexture']['index']]['source']];view=d['bufferViews'][image['bufferView']];offset=view.get('byteOffset',0);saved=np.array(Image.open(io.BytesIO(z[offset:offset+view['byteLength']])).convert('RGBA'));source=np.array(Image.open(B/f'four-reference-state-inputs-v26/{phase}-known-source.png').convert('RGBA'));assert np.array_equal(saved,source)
alltri=np.array(alltri);distance,index=lookup.query(alltri.mean(axis=1));target=expected[index];permutation_errors=[]
for order in [(0,1,2),(0,2,1),(1,0,2),(1,2,0),(2,0,1),(2,1,0)]:permutation_errors.append(np.linalg.norm(alltri-target[:,order],axis=2).max(axis=1))
max_geometry_error=float(np.min(permutation_errors,axis=0).max());assert len(alltri)==len(expected);assert max_geometry_error<.0001;assert max(source_uv_errors)<.00001;assert min(source_cosines)>=.05
r=dict(status='SAVED_GEOMETRY_UV_POLICY_PASS',model_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),triangles=len(alltri),maximum_vertex_distance=max_geometry_error,maximum_source_uv_error=float(max(source_uv_errors)),minimum_known_face_cosine=float(min(source_cosines)),source_rgba_exact=True,all_materials_single_sided=True,limits=['Saved geometry, UVs and material JSON only; actual renderer/source-domain checks remain required.']);(OUT/'saved-geometry-material-audit.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))
