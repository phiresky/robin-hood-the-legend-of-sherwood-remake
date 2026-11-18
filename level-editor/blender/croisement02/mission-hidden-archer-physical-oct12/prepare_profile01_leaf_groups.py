"""Coarse source-band foliage groups around a measured cantilever support."""
from pathlib import Path
import json,numpy as np
from PIL import Image
from build_retained_receiver_leaf_proof import load,arr,sha
from qualify import matrix
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';OUT=B/'foliage-group-specs-v1';OUT.mkdir(exist_ok=False);qualification=json.loads((B/'qualification.json').read_text())['rows'][0];states=qualification['art']['states'];frames=[states['initial']['frames'][0],*states['transition']['frames']];angle=np.deg2rad(35)
for phase,frame in zip(['initial','transition-0','transition-1','applied'],frames):
 source=B/'downstream'/frame['image']['path'];assert sha(source)==frame['image']['sha256'];pixels=np.asarray(Image.open(source).convert('RGBA'));rgb=pixels[:,:,:3].astype(np.uint16);key=((rgb[:,:,0]>>3)<<11)|((rgb[:,:,1]>>2)<<5)|(rgb[:,:,2]>>3);body=(pixels[:,:,3]>0)&(key!=0x7c0)&(key!=31);assert int(body.sum())==frame['body_pixels'];yy,xx=np.where(body);observed=np.c_[xx+frame['top_left'][0]+.5,yy+frame['top_left'][1]+.5]
 spec=json.loads((B/f'support-wood-attachment-specs-v1/{phase}.json').read_text());axis=np.array([c['start']for c in spec['controls'][1:]]+[spec['controls'][-1]['end']]);axis=axis[np.argsort(axis[:,0])];model=B/f'private-phase-exports-v1/exports-v1/01-{phase}.glb';d,raw=load(model);p=d['meshes'][0]['primitives'][0];v=arr(d,raw,p['attributes']['POSITION']);v=(np.c_[v,np.ones(len(v))]@matrix(d['nodes'][0]).T)[:,:3];q=np.c_[v[:,0],v[:,2]*np.sin(angle)-v[:,1]*np.cos(angle),v[:,1]*np.sin(angle)+v[:,2]*np.cos(angle)];evidence=[]
 for i,x in enumerate([124,136,148,160,172,184,195]):
  band=observed[abs(observed[:,0]-x)<=5.5];assert len(band);base=[float(x),float(np.interp(x,axis[:,0],axis[:,1])),float(np.interp(x,axis[:,0],axis[:,2]))]
  for side,endpoint_y in [('upper',float(np.quantile(band[:,1],.05))),('lower',float(np.quantile(band[:,1],.95)))]:
   if abs(endpoint_y-base[1])<2:continue
   point=np.array([x,endpoint_y]);distance=np.linalg.norm(q[:,:2]-point,axis=1);near=np.flatnonzero(distance<=distance.min()+.6);depth=float(np.median(q[near,2]))-2;endpoint=[x,endpoint_y,depth];width=5.8 if i in [0,6] else 6.5
   spec['controls'].append(dict(name=f'coarse foliage group {i} {side}',kind='tapered-leaf',start=base,end=endpoint,half_width=width,half_depth=width*.7,camber=.4,roll_deg=(-1 if i%2 else 1)*10));evidence.append(dict(station=x,side=side,source_band_pixels=len(band),projected_source_envelope=[float(band[:,1].min()),float(band[:,1].max())],group_tip=endpoint))
 points=np.array([v for c in spec['controls']for v in[c['start'],c['end']]]);spec['grid_bounds']=np.c_[points.min(0)-9,points.max(0)+9].tolist();spec['grid_step']=.8;spec['output']=f'level-editor/work/active/croisement02/profile01-current-input-v1/foliage-group-{phase}-prototype-v1';spec['coarse_source_evidence']=evidence;spec['source_interpretation']='Source-supported curtain foliage groups on a right-attached cantilever. Seven fixed horizontal source bands define upper/lower cluster extents; no geometry per dither pixel. The source art does not establish individual leaf count or unseen depth; closed tapered groups are a private shape hypothesis using only permitted reference form.';spec['limits']+=['Prototype envelope may not cover every observed extremity; quantify before material/capture qualification.','No inferred textures synthesized or approved.'];(OUT/f'{phase}.json').write_text(json.dumps(spec,indent=2)+'\n')
print(OUT)
