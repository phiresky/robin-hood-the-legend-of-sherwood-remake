"""Validate independent cap and shaft observations against saved GLB triangles."""
from pathlib import Path
import argparse,json,struct,sys,hashlib
import numpy as np
R=Path(__file__).resolve().parents[3];D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';p=argparse.ArgumentParser();p.add_argument('--candidate',required=True);p.add_argument('--shared-pool',required=True);p.add_argument('--include-medium-shafts',action='store_true');args=p.parse_args();out=D/args.candidate;fit=json.loads((out/'fit.json').read_text());raw=(out/'model.glb').read_bytes();size=struct.unpack_from('<I',raw,12)[0];doc=json.loads(raw[20:20+size]);payload=raw[28+size:];types={5126:'<f4',5125:'<u4'}
def accessor(index):
 a=doc['accessors'][index];b=doc['bufferViews'][a['bufferView']];n={'VEC3':3,'SCALAR':1}[a['type']];return np.frombuffer(payload,dtype=types[a['componentType']],count=a['count']*n,offset=b.get('byteOffset',0)+a.get('byteOffset',0)).reshape(-1,n)
vertices=[];triangles=[];owners=[]
for i,node in enumerate(doc['nodes']):
 if 'mesh'not in node:continue
 assert not any(k in node for k in('matrix','translation','rotation','scale'));primitive=doc['meshes'][node['mesh']]['primitives'][0];v=accessor(primitive['attributes']['POSITION']).astype(float);t=accessor(primitive['indices']).reshape(-1,3);vertices.append(v);triangles.append(v[t]);owners.extend([i]*len(t))
triangles=np.concatenate(triangles);owners=np.array(owners);caps=[q for q in json.loads((D/'independent-static-trace-oct20-v1/review.json').read_text())['observations']if q['confidence']=='high'];shafts=[q for q in json.loads((D/'independent-static-shaft-oct20-v1/observations.json').read_text())['observations']if (q['confidence']=='high'or args.include_medium_shafts and q['confidence']=='medium')and q['associated_cap']in{q['id']for q in caps}];samples=[]
for q in caps:samples.extend([np.array(q['map_center_px'])+[dx,dy]for dy in(-2,0,2)for dx in(-2,0,2)])
for q in shafts:
 ends=np.array(q['map_coordinates']['axis_visible']);d=ends[1]-ends[0];n=np.array([-d[1],d[0]])/np.linalg.norm(d)
 for t in np.linspace(0,1,9):samples.extend([ends[0]+t*d+n*offset for offset in(-q['uncertainty_px'],0,q['uncertainty_px'])])
samples=np.array(samples);S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));P=np.array([[1,0,0],[0,-C,S]]);view=np.array([0,S,C]);axis=np.array(fit['axis']);axes=np.array(fit.get('axes',[fit['axis']]*len(vertices)));sys.path.insert(0,str(R/'level-editor/refinement'));import render_slots
render_slots.acquire(directory=args.shared_pool)
try:
 uv=triangles@P.T;depth=triangles@view;e1=uv[:,1]-uv[:,0];e2=uv[:,2]-uv[:,0];den=e1[:,0]*e2[:,1]-e1[:,1]*e2[:,0];safe=np.where(abs(den)>1e-10,den,1);delta=samples[:,None]-uv[None,:,0];u=(delta[:,:,0]*e2[None,:,1]-delta[:,:,1]*e2[None,:,0])/safe;v=(e1[None,:,0]*delta[:,:,1]-e1[None,:,1]*delta[:,:,0])/safe;w=1-u-v;valid=(u>=-1e-8)&(v>=-1e-8)&(w>=-1e-8)&(abs(den)[None,:]>1e-10);z=np.where(valid,w*depth[None,:,0]+u*depth[None,:,1]+v*depth[None,:,2],-np.inf);nearest=z.argmax(1);hit=np.isfinite(z.max(1));body=np.where(hit,owners[nearest],-1);normal=np.cross(triangles[:,1]-triangles[:,0],triangles[:,2]-triangles[:,0]);end=hit&(abs(np.sum(normal[nearest]*axes[owners[nearest]],axis=1))/np.maximum(np.linalg.norm(normal[nearest],axis=1),1e-12)>.99);end_centers=[]
 for i,vv in enumerate(vertices):
  axial=vv@axes[i];cap_xy=vv[axial>axial.max()-.001]@P.T;end_centers.append((cap_xy.min(0)+cap_xy.max(0))/2)
 rows=[]
 for i,q in enumerate(caps):
  mid=i*9+4;b=int(body[mid]);error=float(np.linalg.norm(end_centers[b]-q['map_center_px']))if b>=0 else None;rows.append(dict(cap=q['id'],body=b,center_on_end=bool(end[mid]),end_samples=int(end[i*9:(i+1)*9].sum()),actual_cap_center_error_px=error,uncertainty_px=q['center_uncertainty_px']))
 capowners={q['cap']:q['body']for q in rows};shaft_rows=[]
 for i,q in enumerate(shafts):
  start=len(caps)*9+i*27;hits=body[start:start+27].reshape(9,3);count=int(np.any(hits==capowners[q['associated_cap']],axis=1).sum());shaft_rows.append(dict(shaft=q['id'],body=capowners[q['associated_cap']],matching_samples=count,sample_count=9,first_hit_owners=hits.tolist()))
 passed=all(q['center_on_end']and q['actual_cap_center_error_px']<=q['uncertainty_px']for q in rows)and len({q['body']for q in rows})==len(caps)and all(q['matching_samples']==9 for q in shaft_rows);report={'status':'SAVED_SOURCE_OBSERVATION_PASS'if passed else'SAVED_SOURCE_OBSERVATION_HOLD','model_sha256':hashlib.sha256(raw).hexdigest(),'cap_center_method':'Saved projected cap bounding-box center; independent of vertex density','cap_observations':rows,'shaft_observations':shaft_rows,'limits':['Observed center/medial-ray samples are source constraints, not complete native silhouette/material verification.','No source RGB bake or approval claimed.']};(out/('source-ray-readback-with-medium.json'if args.include_medium_shafts else'source-ray-readback.json')).write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
finally:render_slots.release()
