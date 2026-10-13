"""Read saved candidate topology, poses, texture bytes and fixed native scope."""
from pathlib import Path
from collections import Counter
import json,sys,numpy as np
from PIL import Image
from build_retained_receiver_leaf_proof import load,arr,sha
from audit_retained_receiver_leaf_proof import image_bytes,material_semantics
ROOT=Path(__file__).resolve().parents[4];BASE=ROOT/'level-editor/work/active/croisement02';INPUT=BASE/'temporal-v3-diagnostic-input/input';OUT=BASE/(sys.argv[1] if len(sys.argv)>1 else 'connected-sprig-candidate-v2')
def cross2(a,b):return a[...,0]*b[...,1]-a[...,1]*b[...,0]
def coverage(tri,points):
 result=np.zeros(len(points),bool)
 for face in tri:
  a,b,c=face[:,:2];den=cross2(b-a,c-a)
  if abs(den)<1e-12:continue
  use=(points[:,0]>=min(a[0],b[0],c[0]))&(points[:,0]<=max(a[0],b[0],c[0]))&(points[:,1]>=min(a[1],b[1],c[1]))&(points[:,1]<=max(a[1],b[1],c[1]))
  ids=np.flatnonzero(use&~result)
  if not len(ids):continue
  u=cross2(points[ids]-a,c-a)/den;v=cross2(b-a,points[ids]-a)/den;result[ids[(u>=-1e-7)&(v>=-1e-7)&(u+v<=1+1e-7)]]=True
 return result
source,sourcebin=load(INPUT/'untouched-bounded-comparator.glb');construction=json.loads((OUT/'construction.json').read_text());manifest=json.loads((INPUT.parent/'original/browser-v1/manifest.json').read_text());yy,xx=np.mgrid[9:40,490:526];points=np.c_[xx.ravel()+.5,yy.ravel()+.5];r=np.deg2rad(35);rows=[]
for entry in construction['frames']:
 assert sha(Path(entry['path']))==entry['sha256'];d,b=load(Path(entry['path']));frame=entry['frame'];sam=d['animations'][0]['samplers'][0];times=arr(d,b,sam['input']).ravel();weights=arr(d,b,sam['output']).reshape(len(times),-1)[frame];topology=[];covers=[]
 for meshid in [0,1]:
  parts=d['meshes'][meshid]['primitives'];pos=arr(d,b,parts[0]['attributes']['POSITION']).astype(float)
  for target,w in zip(parts[0].get('targets',[]),weights):pos+=arr(d,b,target['POSITION'])*w
  indices=np.concatenate([arr(d,b,p['indices']).reshape(-1,3)for p in parts]);tri=pos[indices];areas=np.linalg.norm(np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]),axis=1);edges=Counter(tuple(sorted((int(a),int(c))))for t in indices for a,c in zip(t,np.roll(t,-1)));winding=Counter((int(a),int(c))for t in indices for a,c in zip(t,np.roll(t,-1)));bad=sum(n!=2 for n in edges.values());unbalanced=sum(winding[(a,c)]!=winding[(c,a)]for a,c in edges)
  topology.append(dict(mesh=meshid,triangles=len(indices),degenerate_faces=int((areas==0).sum()),nonmanifold_edges=bad,winding_imbalances=unbalanced,minimum_double_area=float(areas.min())))
  assert not bad and not unbalanced and (areas>0).all(),topology[-1]
  world=pos+np.array(d['nodes'][meshid]['translation']);screen=np.c_[world[:,0],world[:,2]*np.sin(r)-world[:,1]*np.cos(r)];covers.append(coverage(screen[indices],points))
 native,nb=load(INPUT/f'temporal-native-materials-v3/frame-{frame:02}.glb');assert image_bytes(native,nb,native['meshes'][0]['primitives'][0]['material'])==image_bytes(d,b,d['meshes'][0]['primitives'][0]['material'])
 if construction.get('native_background_receiver'):
  background=ROOT/'level-editor/library/mission-states/croisement02/resources'/f"{construction['background_sha256']}.png"
  assert sha(background)==construction['background_sha256'];assert background.read_bytes()==image_bytes(d,b,d['meshes'][1]['primitives'][0]['material'])
 else:
  assert image_bytes(source,sourcebin,source['meshes'][0]['primitives'][0]['material'])==image_bytes(d,b,d['meshes'][1]['primitives'][0]['material'])
  assert material_semantics(source,source['meshes'][0]['primitives'][0]['material'])==material_semantics(d,d['meshes'][1]['primitives'][0]['material'])
 original=np.array(Image.open(INPUT.parent/'original/browser-v1'/manifest['rows'][0]['frames'][frame]['color']['path']));scope=original[9:40,490-104:526-104,3].ravel()>0;alpha=np.array(Image.open(INPUT/f'independent-native-windows/frame-{frame:02}-source-window.png'))[:,:,3].ravel()>0;owner=scope&alpha;receiver=scope&~alpha
 rows.append(dict(frame=frame,topology=topology,native_image_exact=True,receiver_front_source_image_exact=True,receiver_uses_native_background=bool(construction.get('native_background_receiver')),expected_owner=int(owner.sum()),owner_geometry_missing=int((owner&~covers[0]).sum()),owner_missing_positions=points[owner&~covers[0]].tolist(),receiver_body_missing=int((receiver&~covers[1]).sum()),receiver_missing_positions=points[receiver&~covers[1]].tolist()))
report=dict(status='PASS_SAVED_NEW_BODY_TOPOLOGY_AND_SOURCE_TEXTURE_BYTES_COVERAGE_DIAGNOSTIC_ONLY',rows=rows,limits=['Geometry coverage is CPU projected silhouette only; no material alpha, draw-order, depth or actual appearance pass.','Receiver missing count excludes unchanged outside source pieces; classify exact locations before judging failure.','New inferred depth deliberately differs from original comparator.','No native receiver identity proof.'])
(OUT/'saved-topology-material-pose-audit.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps([(r['frame'],r['owner_geometry_missing'],r['receiver_body_missing'])for r in rows]))
