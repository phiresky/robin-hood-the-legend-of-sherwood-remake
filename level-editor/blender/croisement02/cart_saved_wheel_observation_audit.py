"""Check independent hub intervals against every saved candidate hub silhouette."""
import hashlib,json,struct
import numpy as np
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,load
from cart_panel_surface_points import BASIS


def distance(point,uv,faces):
    triangles=uv[faces];a=triangles[:,0];b=triangles[:,1]-a;c=triangles[:,2]-a;det=b[:,0]*c[:,1]-b[:,1]*c[:,0];valid=np.abs(det)>1e-10;q=point-a
    u=np.divide(q[:,0]*c[:,1]-q[:,1]*c[:,0],det,out=np.zeros_like(det),where=valid);v=np.divide(b[:,0]*q[:,1]-b[:,1]*q[:,0],det,out=np.zeros_like(det),where=valid)
    if np.any(valid&(u>=0)&(v>=0)&(u+v<=1)):return 0.
    best=float('inf')
    for i,j in [(0,1),(1,2),(2,0)]:
        start=triangles[:,i];direction=triangles[:,j]-start;length=np.sum(direction**2,axis=1);t=np.clip(np.divide(np.sum((point-start)*direction,axis=1),length,out=np.zeros_like(length),where=length>1e-12),0,1);best=min(best,float(np.linalg.norm(start+t[:,None]*direction-point,axis=1).min()))
    return best


def main():
    root=OUT/'south-cart';dest=root/'independent-aperture-shared-body-candidate-v2';op=root/'independent-wheel-body-observations-oct20-v1/observations.json';assert hashlib.sha256(op.read_bytes()).hexdigest()=='5bb381d15cd98193a61aacc74066ba88d91a7cc749fdb3f9ac424760b83a4627';obs=json.loads(op.read_text());m=json.loads((dest/'manifest.json').read_text());raw=(dest/'candidate.glb').read_bytes();assert hashlib.sha256(raw).hexdigest()==m['model_sha256'];size=struct.unpack_from('<I',raw,12)[0];doc=json.loads(raw[20:20+size]);binary=raw[28+size:]
    def read(index,width):
        a=doc['accessors'][index];v=doc['bufferViews'][a['bufferView']];return np.frombuffer(binary,'<f4',a['count']*width,v.get('byteOffset',0)+a.get('byteOffset',0)).reshape(-1,width).astype(float)
    channels={c['target']['path']:doc['animations'][0]['samplers'][c['sampler']]for c in doc['animations'][0]['channels']};rt=read(channels['rotation']['input'],1)[:,0];quats=read(channels['rotation']['output'],4);tt=read(channels['translation']['input'],1)[:,0];pos=read(channels['translation']['output'],3);hubs=[(n,v,f)for n,v,f in load(dict(model=str((dest/'candidate.glb').resolve()),model_sha256=m['model_sha256'],position=m['position']))if n.startswith('Hub ')];assert len(hubs)==4;rows=[]
    for row in obs['frames']:
        index=row['native_frame']-73;t=rt[index];rotation=Rotation.from_quat(quats[index]);translation=np.array([np.interp(t,tt,pos[:,j])for j in range(3)]);projected=[(n,(rotation.apply(v-m['pivot'])+translation)@BASIS.T,f)for n,v,f in hubs]
        for hub in row['hubs']:
            scores=[dict(part=n,minimum_projected_surface_distance_px=distance(np.array(hub['map_xy']),uv[:,:2],f))for n,uv,f in projected];best=min(scores,key=lambda s:s['minimum_projected_surface_distance_px']);rows.append(dict(native_frame=row['native_frame'],observation=hub,all_hub_distances=scores,best=best,intersects_any_hub_uncertainty=best['minimum_projected_surface_distance_px']<=hub['uncertainty_px']))
    report=dict(model_sha256=m['model_sha256'],independent_wheel_observations_sha256=hashlib.sha256(op.read_bytes()).hexdigest(),rows=rows,observations=len(rows),failed_necessary_hub_coverage=sum(not r['intersects_any_hub_uncertainty']for r in rows),limits=['No physical left/right hub identity is assumed: test conservatively accepts any of allfour projected hub surfaces.','A passing interval intersection does not prove center matching, visibility, rigid attachment or correct pose.','A failure means no physical hub surface falls in that observed hub uncertainty disk for this candidate.','No rim, phase99 disappearance or detachment conclusion is drawn.']);(dest/'independent-wheel-observation-audit.json').write_text(json.dumps(report,indent=2)+'\n');print({k:report[k]for k in ['observations','failed_necessary_hub_coverage']});print([(r['native_frame'],r['observation']['id'],round(r['best']['minimum_projected_surface_distance_px'],3))for r in rows if not r['intersects_any_hub_uncertainty']])

if __name__=='__main__':main()
