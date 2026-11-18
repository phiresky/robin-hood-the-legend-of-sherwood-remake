"""Infer short support twigs between existing axes and unsupported opaque foliage."""
from pathlib import Path
import sys,json,math
import numpy as np
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parent))
from build_retained_receiver_leaf_proof import load,arr
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1'
for phase in ['transition-0','transition-1','applied']:
 p=B/'remaining-state-geometry-v31'/phase;failed=[r['lobe'] for r in json.loads((p/'alpha-contact-audit.json').read_text())['rows'] if not r['opaque_axis_crossings']];controls=json.loads((p/'support-spec.json').read_text())['controls'];g,z=load(p/'saved/model.glb');s,c=math.sin(math.radians(35)),math.cos(math.radians(35));source=np.array(Image.open(B/f'four-reference-state-inputs-v26/{phase}-known-source.png'));frame=next(r['frame'] for r in json.loads((B/'four-reference-state-inputs-v26/inputs.json').read_text())['rows'] if r['phase']==phase);ox,oy=np.array(frame['top_left'])-1;yy,xx=np.where(source[:,:,3]>=128);samples=np.c_[xx+ox+.5,yy+oy+.5];extra=[]
 for k in failed:
  mesh=next(m for m in g['meshes'] if m['name']==f'Closed reference-profile lobe {k}');pr=next(pr for pr in mesh['primitives'] if g['materials'][pr['material']]['name']=='Exact native source projection');q=arr(g,z,pr['attributes']['POSITION']);tri=np.c_[q[:,0],s*q[:,2]-c*q[:,1],c*q[:,2]+s*q[:,1]].reshape(-1,3,3);targets=[]
  for t in tri:
   a=t[1,:2]-t[0,:2];b=t[2,:2]-t[0,:2];det=np.linalg.det(np.array([a,b]));off=samples-t[0,:2];u=(off[:,0]*b[1]-off[:,1]*b[0])/det;v=(a[0]*off[:,1]-a[1]*off[:,0])/det;ok=(u>.1)&(v>.1)&(u+v<.9)
   for idx in np.where(ok)[0]:targets.append(np.r_[samples[idx],t[0,2]+u[idx]*(t[1,2]-t[0,2])+v[idx]*(t[2,2]-t[0,2])])
  assert targets
  center=tri.reshape(-1,3).mean(0);best=None
  for target in targets:
   for ci,control in enumerate(controls):
    a=np.array(control['start']);b=np.array(control['end']);v=b-a;f=np.clip(np.dot(target-a,v)/np.dot(v,v),.05,.95);start=a+f*v;distance=np.linalg.norm(target-start);score=distance+.2*np.linalg.norm(target[:2]-center[:2])
    if best is None or score<best[0]:best=(score,start,target,ci,distance)
  _,start,target,ci,distance=best;direction=(target-start)/distance;end=target+direction*1.5
  extra.append(dict(name=f'Inferred opaque lobe {k} twig',kind='tapered-branch',start=start.tolist(),end=end.tolist(),half_width=.65,half_depth=.65,end_radius=.38,evidence=dict(lobe=k,axis_control=ci,opaque_crossing=target.tolist(),inferred_length=float(distance+1.5))))
 out=B/'remaining-state-geometry-v32';out.mkdir(exist_ok=True);(out/f'{phase}-branchlets.json').write_text(json.dumps(extra,indent=2)+'\n');print(phase,[(x['evidence']['lobe'],x['evidence']['inferred_length']) for x in extra])
