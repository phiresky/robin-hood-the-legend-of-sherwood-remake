"""Track adjacent revealed wheel images without inventing rejected phase steps."""
import hashlib,json
import numpy as np
from PIL import Image
from scipy.ndimage import map_coordinates
from cart_motion_glb_survey import load,OUT,LIB,SIN,COS

def main():
    scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];contract=json.loads((LIB/scope['contract']['path']).read_text());owners={o['id']:o for o in contract['native']['elements']};binding=scope['family']['physical']['applied'][0];meshes={n:v for n,v,_ in load(binding)};center=lambda v:(v.min(0)+v.max(0))/2
    centers=[center(meshes[f'Wheel {a} 1'])for a in ('0','71.1439847602045')];length=centers[1]-centers[0];length/=np.linalg.norm(length);axis=centers[0]-center(meshes['Wheel 0 -1']);axis/=np.linalg.norm(axis);radial=np.cross(axis,length);radial/=np.linalg.norm(radial);projection=np.array([[1,0,0],[0,-COS,SIN]])@np.column_stack([length,radial]);xx,yy=np.meshgrid(np.arange(-16,17,2),np.arange(-16,17,2));grid=np.c_[xx.ravel(),yy.ravel()];grid=grid[(np.linalg.norm(grid,axis=1)>=5)&(np.linalg.norm(grid,axis=1)<=16)]
    degrees=np.arange(-24,24.01,.5);angles=np.radians(degrees);rot=np.array([[[np.cos(a),-np.sin(a)],[np.sin(a),np.cos(a)]]for a in angles]);rotated=np.einsum('ij,ajk,pk->api',projection,rot,grid);offsets=np.array([[x,y]for y in (-2,-1,0,1,2)for x in (-2,-1,0,1,2)])
    sequence=[('target31',i,i)for i in range(90,99)]+[('target32',i+1,i)for i in range(33)];images={}
    for owner_id,index,frame_id in sequence:
        owner=owners[owner_id];f=owner['frames'][index];raw=(LIB/f['path']).read_bytes();assert hashlib.sha256(raw).hexdigest()==f['sha256'];images[(owner_id,index)]=(np.array(Image.open(LIB/f['path']).convert('RGBA'),dtype=float),np.array(owner['display_position'])+f['offset'],f['sha256'])
    trace_path=OUT/'inputs/native/Emb05_FoB_MP/trace.jsonl';trace=trace_path.read_bytes();ticks={31:{},32:{}}
    for line in trace.splitlines():
        event=json.loads(line)
        for index in ticks:
            owner=next(o for o in event['owners']if o['source_index']==index)['sprite']
            if owner['active']and owner['row']==1:ticks[index].setdefault(owner['frame'],event['tick'])
    rows=[]
    for wheel,center3 in enumerate(centers):
        screen=np.array([center3[0],center3[2]*SIN-center3[1]*COS]);absolute=0.
        for at in range(len(sequence)-2,-1,-1):
            old=sequence[at];later=sequence[at+1];ref,ref_origin,_=images[later[:2]];im,origin,digest=images[old[:2]];points=screen+grid@projection.T-ref_origin;reference=map_coordinates(ref[:,:,:3].mean(2),[points[:,1],points[:,0]],order=1);reference-=reference.mean();energy=float(reference@reference);coords=screen+offsets[:,None,None,:]+rotated[None,:,:,:]-origin;shape=coords.shape[:-1];flat=coords.reshape(-1,2);pixels=map_coordinates(im[:,:,:3].mean(2),[flat[:,1],flat[:,0]],order=1).reshape(shape);alpha=map_coordinates(im[:,:,3],[flat[:,1],flat[:,0]],order=0).reshape(shape);pixels-=pixels.mean(axis=-1,keepdims=True);score=np.einsum('oap,p->oa',pixels,reference)/np.sqrt(np.maximum(np.sum(pixels*pixels,axis=-1)*energy,1e-12));score[np.mean(alpha>0,axis=-1)<.98]=-2;o,a=np.unravel_index(score.argmax(),score.shape);best=float(score[o,a]);second=float(score[:,abs(degrees-degrees[a])>=10].max());accepted=bool(best>=.90 and best-second>=.015 and abs(degrees[a])<24)
            if accepted and absolute is not None:absolute+=float(degrees[a])
            else:absolute=None
            tick=ticks[int(old[0][-2:])][old[2]];later_tick=ticks[int(later[0][-2:])][later[2]]
            rows.append(dict(wheel=wheel,owner=old[0],native_frame=old[2],source_sha256=digest,simulation_tick=tick,next_simulation_tick=later_tick,step_degrees=float(degrees[a]),next_frame_center_offset=offsets[o].tolist(),ncc=best,distinct_step_margin=best-second,accepted=accepted,terminal_relative_phase=absolute))
    dest=OUT/'south-cart/revealed-wheel-steps-v2';dest.mkdir(exist_ok=True);report=dict(status='Adjacent source-image phase steps; gaps remain explicit',trace_sha256=hashlib.sha256(trace).hexdigest(),model_sha256=binding['model_sha256'],samples=len(rows),accepted=sum(r['accepted']for r in rows),terminal_connected=sum(r['terminal_relative_phase']is not None for r in rows),rows=rows,limits=['Fixed terminal wheel plane; only settled body frames90 onward.','Accepted local steps may accumulate uncertainty; no source phase RGB or final motion approval.','Rejected matches never become an absolute phase by extrapolation.'])
    (dest/'steps.json').write_text(json.dumps(report,indent=2)+'\n');print({k:v for k,v in report.items()if k!='rows'})
if __name__=='__main__':main()
