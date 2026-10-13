from pathlib import Path
import json,struct,math
import numpy as np
from PIL import Image
B=Path(__file__).resolve().parent;O=B/'coherent-owner-body-v27';source=(B/'audit-coherent-owner-body-v25.py').read_text().split('rows=[]\nfor phase')[0]
source=source.replace('for ti,tri in enumerate(indices):','for ti in np.flatnonzero(np.all(xy[indices].max(axis=1)>=ROI_MIN,axis=1)&np.all(xy[indices].min(axis=1)<=ROI_MAX,axis=1)):\n   tri=indices[ti]')
source=source.replace('inside=(u>=-1e-8)&(v>=-1e-8)&(u+v<=1+1e-8);','inside=np.ones(len(x),bool)\n   for ea,eb in zip(t,np.roll(t,-1,axis=0)):\n    edge=eb-ea;cross=edge[0]*(y+.5-ea[1])-edge[1]*(x+.5-ea[0]);top_left=edge[1]>0 or(edge[1]==0 and edge[0]<0);inside&=(cross<0)|((cross==0)&top_left)\n   ')
contexts=[]
for version in [26,27]:
 text=source.replace('coherent-owner-body-v25/phase-',f'coherent-owner-body-v{version}/phase-');ctx={'__file__':str(B/'audit-coherent-owner-body-v25.py')};exec(text,ctx);contexts.append(ctx)
selected=json.loads((O/'construction.json').read_text())['rows'][0]['selected_faces'];rows=[]
for phase in range(14):
 raw=(B/f'coherent-owner-body-v26/phase-{phase:02}.glb').read_bytes();n=struct.unpack_from('<I',raw,12)[0];g=json.loads(raw[20:20+n]);blob=raw[28+n:]
 def acc(i):
  a=g['accessors'][i];v=g['bufferViews'][a['bufferView']];return np.frombuffer(blob,dtype={5126:'<f4',5125:'<u4'}[a['componentType']],count=a['count']*{'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}[a['type']],offset=v.get('byteOffset',0)+a.get('byteOffset',0)).reshape(a['count'],-1).astype(float)
 p=g['meshes'][0]['primitives'][0];pos=acc(p['attributes']['POSITION']);
 if phase:pos+=acc(p['targets'][phase-1]['POSITION'])
 tri=acc(p['indices']).astype(int).reshape(-1,3)[selected];world=(np.c_[pos,np.ones(len(pos))]@contexts[0]['ns']['world'][0].T)[:,:3];angle=math.radians(35);xy=np.c_[world[:,0]-594,world[:,2]*math.sin(angle)-world[:,1]*math.cos(angle)-659];lo=np.floor(xy[tri].reshape(-1,2).min(0)-1);hi=np.ceil(xy[tri].reshape(-1,2).max(0)+1);roi=np.zeros((357,368),bool);roi[int(lo[1]):int(hi[1])+1,int(lo[0]):int(hi[0])+1]=True
 for ctx in contexts:ctx.update(ROI_MIN=lo,ROI_MAX=hi)
 before,bd,bo=contexts[0]['raster'](phase,True);after,ad,ao=contexts[1]['raster'](phase,True);native=np.array(Image.open(B/f'review-v1/native-{phase:02}.png'));domain=native[:,:,3]>0;changed=np.any(before!=after,axis=2)&roi;dchanged=(bd!=ad)&roi;static=roi&~domain;known=roi&domain;oldbad=known&np.any(before!=native,axis=2);newbad=known&np.any(after!=native,axis=2);wood=[245,130];r={'phase':phase,'affected_possible_bbox':[lo.tolist(),hi.tolist()],'checked_pixels':int(roi.sum()),'old_native_mismatches':int(oldbad.sum()),'new_native_mismatches':int(newbad.sum()),'outside_source_rgba_changed':int((changed&static).sum()),'outside_source_depth_changed':int((dchanged&static).sum()),'source_depth_changes':int((dchanged&known).sum()),'source_rgba_changes':int((changed&known).sum()),'residual_174_192':after[192,174].tolist()if roi[192,174]else None,'changes':[{'xy':[int(x),int(y)],'before':before[y,x].tolist(),'after':after[y,x].tolist(),'old_depth':float(bd[y,x])if np.isfinite(bd[y,x])else None,'new_depth':float(ad[y,x])if np.isfinite(ad[y,x])else None}for y,x in np.argwhere(changed|dchanged)]};rows.append(r);print({k:v for k,v in r.items()if k!='changes'},flush=True)
report={'status':'PASS_FOCUSED_CPU_SHARED_EDGE_COVERAGE'if all(r['new_native_mismatches']==r['outside_source_rgba_changed']==r['outside_source_depth_changed']==0 for r in rows)else'FAIL_FOCUSED_CPU_SHARED_EDGE_COVERAGE','rows':rows,'scope':'All pixel centers within bounding union of the changed closed cell for every phase; unchanged material and geometry proof applies outside. Uses measured1/16vertex quantization and top-left edge inclusion.','limits':['Actual GPU remains authoritative; no final appearance/geometry approval','This is a bounded V26→V27 preservation comparison, not waiver of V26 broader source/static review']};(O/'focused-raster-proof.json').write_text(json.dumps(report,indent=2)+'\n')
