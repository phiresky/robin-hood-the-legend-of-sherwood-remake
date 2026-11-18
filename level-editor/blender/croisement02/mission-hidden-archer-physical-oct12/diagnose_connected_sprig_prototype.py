"""Unmodified native scope coverage and sampled receiver contact diagnosis."""
from pathlib import Path
import json,sys,numpy as np
from PIL import Image
from scipy.special import logsumexp
from build_retained_receiver_leaf_proof import load,arr,INPUT,sha
ROOT=Path(__file__).resolve().parents[4];OUT=ROOT/(sys.argv[1] if len(sys.argv)>1 else 'level-editor/work/active/croisement02/connected-sprig-prototype-v1')
mesh=np.load(OUT/'solid-mesh.npz');v=mesh['art_depth_vertices'];tri=v[mesh['triangles']];report=json.loads((OUT/'topology-and-interpretation.json').read_text())
y,x=np.mgrid[9:40,490:526];points=np.c_[x.ravel()+.5,y.ravel()+.5];cover=np.zeros(len(points),bool)
def cross2(a,b):return a[...,0]*b[...,1]-a[...,1]*b[...,0]
for face in tri:
 a,b,c=face[:,:2];den=cross2(b-a,c-a)
 if abs(den)<1e-12:continue
 u=cross2(points-a,c-a)/den;w=cross2(b-a,points-a)/den;cover|=(u>=-1e-8)&(w>=-1e-8)&(u+w<=1+1e-8)
cover=cover.reshape(31,36);rows=[]
base=INPUT.parent;manifest=json.loads((base/'original/browser-v1/manifest.json').read_text())
for frame in range(14):
 native=np.array(Image.open(INPUT/f'independent-native-windows/frame-{frame:02}-source-window.png'))[:,:,3]>0
 # Full independent window, not a scope cut to candidate silhouette.
 original=np.array(Image.open(base/'original/browser-v1'/manifest['rows'][0]['frames'][frame]['color']['path']))
 scope=original[9:40,490-104:526-104,3]>0;expected=native&scope
 missing=native&~cover;rows.append(dict(frame=frame,expected_owner=int(expected.sum()),covered_expected_owner=int((expected&cover).sum()),missing_expected_owner=int((expected&~cover).sum()),missing_expected_centers=points[(expected&~cover).ravel()].tolist(),native_window_pixels=int(native.sum()),covered=int((native&cover).sum()),outside_prototype=int(missing.sum()),missing_pixel_centers=points[missing.ravel()].tolist()))
def field(p):
 ds=[]
 for item in report['controls']:
  a,b=np.array(item['start'],float),np.array(item['end'],float);mid=(a+b)/2;t=b-a;length=np.linalg.norm(t);t/=length;s=np.cross(t,[0,0,1]);s/=np.linalg.norm(s);n=np.cross(t,s);q=p-mid;d=np.c_[q@t/(length/2+.5),q@s/item['half_width'],q@n/item['half_depth']];ds.append((np.linalg.norm(d,axis=1)-1)*min(item['half_width'],item['half_depth']))
 return -logsumexp(-np.array(ds)*5,axis=0)/5
d,b=load(INPUT/'untouched-bounded-comparator.glb');W=np.array(d['nodes'][0]['matrix']).reshape(4,4).T;r=np.deg2rad(35);contacts=[]
for primitive,p in enumerate(d['meshes'][0]['primitives']):
 pos=arr(d,b,p['attributes']['POSITION']);world=(np.c_[pos,np.ones(len(pos))]@W.T)[:,:3];q=np.c_[world[:,0],world[:,2]*np.sin(r)-world[:,1]*np.cos(r),world[:,1]*np.sin(r)+world[:,2]*np.cos(r)];ids=arr(d,b,p['indices']).reshape(-1,3)
 for i,face in enumerate(q[ids]):
  samples=np.array([face[0]+(face[1]-face[0])*u/16+(face[2]-face[0])*w/16 for u in range(17)for w in range(17-u)]);f=field(samples)
  if f.min()<0:contacts.append(dict(primitive=primitive,triangle=i,inside_samples=int((f<0).sum()),min_signed_field=float(f.min()),max_signed_field=float(f.max()),crossing_detected=bool(f.min()<0<f.max())))
result=dict(status='DIAGNOSTIC_NOT_QUALIFIED',scope='All fixed independent native-window pixels, no narrowed scope; static shape prototype compared with all14 native phases, no motion qualification.',coverage=rows,receiver_contact=dict(method='153 barycentric samples per unchanged receiver triangle evaluated against solid implicit field; negative values prove penetration, absence would not prove separation.',triangles_with_penetration=len(contacts),rows=contacts),receiver_sha256=sha(INPUT/'untouched-bounded-comparator.glb'))
(OUT/'coverage-and-contact-diagnosis.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(dict(coverage=[(r['frame'],r['covered_expected_owner'],r['missing_expected_owner'])for r in rows],receiver_triangles_with_penetration=len(contacts))))
