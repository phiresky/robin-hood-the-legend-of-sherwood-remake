"""Verify independent aperture intervals on the actual saved float32 motion."""
import hashlib,json,struct
import numpy as np
from scipy.spatial.transform import Rotation,Slerp
from cart_motion_glb_survey import OUT
from cart_panel_surface_points import BASIS


def main():
    root=OUT/'south-cart';dest=root/'independent-aperture-shared-body-candidate-v2';m=json.loads((dest/'manifest.json').read_text());raw=(dest/'candidate.glb').read_bytes();assert hashlib.sha256(raw).hexdigest()==m['model_sha256'];length=struct.unpack_from('<I',raw,12)[0];doc=json.loads(raw[20:20+length]);binary=raw[28+length:]
    def read(index,width):
        a=doc['accessors'][index];v=doc['bufferViews'][a['bufferView']];return np.frombuffer(binary,'<f4',a['count']*width,v.get('byteOffset',0)+a.get('byteOffset',0)).reshape(-1,width).astype(float)
    channels={c['target']['path']:doc['animations'][0]['samplers'][c['sampler']]for c in doc['animations'][0]['channels']};rt=read(channels['rotation']['input'],1)[:,0];quats=read(channels['rotation']['output'],4);tt=read(channels['translation']['input'],1)[:,0];pos=read(channels['translation']['output'],3)
    reference_path=root/'independent-aperture-interval-correspondence-v1/report.json';reference=json.loads(reference_path.read_text());corners=np.array(reference['reference_world_corners']);observed_path=root/'independent-observations-oct20-v1/observations.json';obs=json.loads(observed_path.read_text());rows=[]
    for index,row in enumerate(obs['frames']):
        assert row['native_frame']==73+index;rotation=Rotation.from_quat(quats[index]);t=rt[index];translation=np.array([np.interp(t,tt,pos[:,j])for j in range(3)]);screen=(rotation.apply(corners-m['pivot'])+translation)@BASIS.T;targets=np.array([f['map_xy']for f in row['features']]);unc=np.array([f['uncertainty_px']for f in row['features']]);errors=np.linalg.norm(screen[:,:2]-targets,axis=1)
        rows.append(dict(native_frame=row['native_frame'],projected_corners=screen[:,:2].tolist(),observed_corners=targets.tolist(),errors_px=errors.tolist(),uncertainty_px=unc.tolist(),pass_intervals=bool(np.all(errors<=unc))))
    angles=np.rad2deg((Rotation.from_quat(quats[1:])*Rotation.from_quat(quats[:-1]).inv()).magnitude())
    report=dict(model_sha256=m['model_sha256'],reference_point_selection_sha256=hashlib.sha256(reference_path.read_bytes()).hexdigest(),independent_observations_sha256=hashlib.sha256(observed_path.read_bytes()).hexdigest(),rows=rows,all60_corners_inside_intervals=all(r['pass_intervals']for r in rows),maximum_normalized_error=max(max(np.array(r['errors_px'])/r['uncertainty_px'])for r in rows),maximum_adjacent_rotation_degrees=float(angles.max()),adjacent_rotation_degrees=angles.tolist(),limits=['Readback uses actual saved float32 rotations and interpolated translations at native keys.','Aperture observation consistency does not establish whole canopy silhouette, full-state source completeness or other-body contacts.','Saved support audit is separate; six excluded parts, cask and pre73 remain unresolved.']);(dest/'saved-aperture-readback.json').write_text(json.dumps(report,indent=2)+'\n');print({k:report[k]for k in ['all60_corners_inside_intervals','maximum_normalized_error','maximum_adjacent_rotation_degrees']})

if __name__=='__main__':main()
