"""Measure revealed wooden wheel phase in its fixed terminal projection plane."""
import hashlib,json
import numpy as np
from scipy.ndimage import map_coordinates
from PIL import Image
from cart_motion_glb_survey import load,OUT,LIB,SIN,COS

def main():
    scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];contract=json.loads((LIB/scope['contract']['path']).read_text());owners={o['id']:o for o in contract['native']['elements']};binding=scope['family']['physical']['applied'][0];meshes={n:v for n,v,_ in load(binding)}
    center=lambda v:(v.min(0)+v.max(0))/2
    centers=[center(meshes[f'Wheel {a} 1'])for a in ('0','71.1439847602045')];length=centers[1]-centers[0];length/=np.linalg.norm(length);axis=centers[0]-center(meshes['Wheel 0 -1']);axis/=np.linalg.norm(axis);radial=np.cross(axis,length);radial/=np.linalg.norm(radial);basis=np.column_stack([length,radial]);projection=np.array([[1,0,0],[0,-COS,SIN]])@basis
    xx,yy=np.meshgrid(np.arange(-16,17,2),np.arange(-16,17,2));grid=np.c_[xx.ravel(),yy.ravel()];grid=grid[(np.linalg.norm(grid,axis=1)>=5)&(np.linalg.norm(grid,axis=1)<=16)]
    angles=np.radians(np.arange(0,360,2));rot=np.array([[[np.cos(a),-np.sin(a)],[np.sin(a),np.cos(a)]]for a in angles]);rotated=np.einsum('ij,ajk,pk->api',projection,rot,grid);offsets=np.array([[x,y]for y in (-1,0,1)for x in (-1,0,1)])
    def image(owner_id,index):
        owner=owners[owner_id];frame=owner['frames'][index];raw=(LIB/frame['path']).read_bytes();assert hashlib.sha256(raw).hexdigest()==frame['sha256'];im=np.array(Image.open(LIB/frame['path']).convert('RGBA'),dtype=float);return im,np.array(owner['display_position'])+frame['offset'],frame['sha256']
    ref,ref_offset,ref_hash=image('target32',33);rows=[]
    for wheel,center3 in enumerate(centers):
        screen=np.array([center3[0],center3[2]*SIN-center3[1]*COS]);at=screen+grid@projection.T-ref_offset;reference=map_coordinates(ref[:,:,:3].mean(2),[at[:,1],at[:,0]],order=1);ra=map_coordinates(ref[:,:,3],[at[:,1],at[:,0]],order=0);assert (ra>0).all()
        reference-=reference.mean();energy=float(reference@reference)
        for owner_id,index,native_frame in [('target31',i,i)for i in range(90,99)]+[('target32',i+1,i)for i in range(33)]:
            im,origin,digest=image(owner_id,index);coords=screen+offsets[:,None,None,:]+rotated[None,:,:,:]-origin;shape=coords.shape[:-1];flat=coords.reshape(-1,2);pixels=map_coordinates(im[:,:,:3].mean(2),[flat[:,1],flat[:,0]],order=1).reshape(shape);alpha=map_coordinates(im[:,:,3],[flat[:,1],flat[:,0]],order=0).reshape(shape);pixels-=pixels.mean(axis=-1,keepdims=True);score=np.einsum('oap,p->oa',pixels,reference)/np.sqrt(np.maximum(np.sum(pixels*pixels,axis=-1)*energy,1e-12));score[np.mean(alpha>0,axis=-1)<.98]=-2
            o,a=np.unravel_index(score.argmax(),score.shape);best=float(score[o,a]);byangle=score.max(0);distance=np.abs((np.arange(180)-a+90)%180-90)*2;runner=float(byangle[distance>=20].max());rows.append(dict(wheel=wheel,owner=owner_id,native_frame=native_frame,presentation_frame=index,source_sha256=digest,phase_degrees=int(a*2),center_offset=offsets[o].tolist(),ncc=best,distinct_angle_margin=best-runner,accepted=best>=.80 and best-runner>=.03))
    dest=OUT/'south-cart/revealed-wheel-phase-v1';dest.mkdir(exist_ok=True);report=dict(status='Source phase diagnostic only; low-confidence samples remain explicitly unresolved',reference_source_sha256=ref_hash,reference_owner='target32',reference_native_frame=32,reference_geometry_sha256=binding['model_sha256'],sample_count=len(rows),accepted_count=sum(r['accepted']for r in rows),rows=rows,limits=['Fixed terminal wheel-plane projection used only after body settles; earlier tipping not fitted.','Two-degree phase grid, +/-1pixel center search; no phase invented for rejected samples.','Phase source comparison does not qualify textures, wheel topology or full cart motion.'])
    (dest/'phase.json').write_text(json.dumps(report,indent=2)+'\n');print({k:v for k,v in report.items()if k!='rows'})
if __name__=='__main__':main()
