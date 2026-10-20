"""Verify corrected source curves and consistent hubs on saved float32 animation."""
import argparse,hashlib,json,struct
from scipy.spatial import ConvexHull
import numpy as np
from scipy.spatial.transform import Rotation,Slerp
from cart_motion_glb_survey import OUT,load
from cart_panel_surface_points import BASIS
from cart_saved_wheel_observation_audit import distance
from cart_trace_source_rims import distances

def samples(ring):
 return np.concatenate([ring[i][None,:]*(1-np.arange(8)[:,None]/8)+ring[(i+1)%len(ring)][None,:]*(np.arange(8)[:,None]/8)for i in range(len(ring))])
def main():
 parser=argparse.ArgumentParser();parser.add_argument('--folder',default='corrected-rim-shared-body-candidate-v2');args=parser.parse_args();root=OUT/'south-cart';dest=root/args.folder;m=json.loads((dest/'manifest.json').read_text());raw=(dest/'candidate.glb').read_bytes();assert hashlib.sha256(raw).hexdigest()==m['model_sha256'];length=struct.unpack_from('<I',raw,12)[0];doc=json.loads(raw[20:20+length]);binary=raw[28+length:]
 def read(index,width):
  a=doc['accessors'][index];v=doc['bufferViews'][a['bufferView']];return np.frombuffer(binary,'<f4',a['count']*width,v.get('byteOffset',0)+a.get('byteOffset',0)).reshape(-1,width).astype(float)
 channels={c['target']['path']:doc['animations'][0]['samplers'][c['sampler']]for c in doc['animations'][0]['channels']};rt=read(channels['rotation']['input'],1)[:,0];quats=read(channels['rotation']['output'],4);tt=read(channels['translation']['input'],1)[:,0];pos=read(channels['translation']['output'],3);rotation=Slerp(rt,Rotation.from_quat(quats));objects=load(dict(model=str((dest/'candidate.glb').resolve()),model_sha256=m['model_sha256'],position=m['position']));v,f=next((v,f)for n,v,f in objects if n=='Physical window frame');pv=v@BASIS.T;ring=[]
 for xy in [[1048,872],[1059,880],[1050,893],[1034,884],[1047,875],[1056,881],[1049,889],[1038,883]]:
  ids=np.where(np.linalg.norm(pv[:,:2]-xy,axis=1)<.002)[0];assert len(ids);ring.append((v[ids[np.argmax(pv[ids,2])]]+v[ids[np.argmin(pv[ids,2])]])/2)
 ring=np.array(ring);centerline=(ring[:4]+ring[4:])/2
 def projected(frame,vertices):
  t=float(np.clip((frame-73)/25,rt[0],rt[-1]));translation=np.array([np.interp(t,tt,pos[:,j])for j in range(3)]);return ((rotation(t).apply(vertices-m['pivot'])+translation)@BASIS.T)[:,:2]
 curvepath=root/'rim-source-curve-trace-oct20-v1/observations-corrected.json';assert hashlib.sha256(curvepath.read_bytes()).hexdigest()==m['corrected_source_curves_sha256'];rows=[]
 for row in json.loads(curvepath.read_text())['frames']:
  uv=projected(row['native_frame'],centerline);target=np.array(row['centerline_map_xy']);errors=np.r_[distances(samples(uv),target),distances(samples(target),uv)];maximum=float(errors.max()/row['uncertainty_px']);rows.append(dict(native_frame=row['native_frame'],projected_midpoint_rim=uv.tolist(),maximum_normalized_curve_error=maximum,pass_curve=maximum<=1))
 hubs=[]
 for packet,key in [('independent-wheel-body-observations-oct20-v1','hubs'),('independent-wheel-late-observations-oct20-v1','features')]:
  for row in json.loads((root/packet/'observations.json').read_text())['frames']:
   for i,point in enumerate(row[key]):
    name=['Hub 0 1','Hub 71.1439847602045 1'][i];v,f=next((v,f)for n,v,f in objects if n==name);error=distance(np.array(point['map_xy']),projected(row['native_frame'],v),f);hubs.append(dict(native_frame=row['native_frame'],part=name,distance_px=error,uncertainty_px=point['uncertainty_px'],pass_hub=error<=point['uncertainty_px']))
 arc_rows=[]
 if m.get('wheel_arc_observations_sha256'):
  arc_path=root/'wheel-rim-source-audit-oct20-v1/observations.json';assert hashlib.sha256(arc_path.read_bytes()).hexdigest()==m['wheel_arc_observations_sha256']
  for row in json.loads(arc_path.read_text())['frames']:
   v,f=next((v,f)for n,v,f in objects if n==row['part_hypothesis']);uv=projected(row['native_frame'],v);hull=uv[ConvexHull(uv).vertices];maximum=float(distances(np.array(row['points_map_xy']),hull).max()/row['uncertainty_px']);arc_rows.append(dict(native_frame=row['native_frame'],maximum_normalized_arc_error=maximum,pass_arc=maximum<=1))
 late=json.loads((root/'panel-led-rest-candidate-v2/manifest.json').read_text());late_native_exact=all(k['rotation']==next(j['rotation']for j in m['keys']if j['native_frame']==k['native_frame'])and k['translation']==next(j['translation']for j in m['keys']if j['native_frame']==k['native_frame'])for k in late['keys']);assert late_native_exact
 angles=np.rad2deg((Rotation.from_quat(quats[1:])*Rotation.from_quat(quats[:-1]).inv()).magnitude());report=dict(wheel_arc_rows=arc_rows,all_wheel_arcs_pass=all(r['pass_arc']for r in arc_rows),late88_to99_native_keys_exact=late_native_exact,model_sha256=m['model_sha256'],corrected_curves_sha256=m['corrected_source_curves_sha256'],curve_rows=rows,all_curves_pass=all(r['pass_curve']for r in rows),maximum_normalized_curve_error=max(r['maximum_normalized_curve_error']for r in rows),hub_rows=hubs,all_consistent_hubs_pass=all(r['pass_hub']for r in hubs),maximum_adjacent_rotation_degrees=float(angles.max()),limits=['Actual saved float32 keys and interpolated translation read back; no fixed material-point correspondences assumed.','Curve fit and necessary hub coverage do not establish full appearance, physical attachment, entry transition, cask or excluded parts.','Support audit and source-camera self-review remain separate.']);(dest/'saved-corrected-source-readback.json').write_text(json.dumps(report,indent=2)+'\n');print({k:report[k]for k in ['all_curves_pass','maximum_normalized_curve_error','all_consistent_hubs_pass','all_wheel_arcs_pass','maximum_adjacent_rotation_degrees']})
if __name__=='__main__':main()
