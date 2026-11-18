"""Measure source-camera visibility changes in the private running-gear proposal."""
import argparse,hashlib,json,struct
import numpy as np
from PIL import Image,ImageDraw
from cart_motion_glb_survey import load,OUT,LIB,SIN,COS

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--lifted',action='store_true');parser.add_argument('--placed',action='store_true');parser.add_argument('--supported',action='store_true');args=parser.parse_args()
    folder=OUT/'south-cart'/('coherent-running-gear-v4'if args.supported else'coherent-running-gear-v3'if args.placed else'coherent-running-gear-v2'if args.lifted else'coherent-running-gear-v1');proposal=json.loads((folder/'proposal.json').read_text());scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];initial=load(scope['family']['physical']['initial'][0]);wreck=load(scope['family']['physical']['applied'][0]);rotation=np.array(proposal['rotation']);translation=np.array(proposal['translation']);moves={p['node']:p['translation']for p in proposal['bearing_moves']};new=[]
    for n,v,f in initial:
        if n.startswith(('Wheel rim ','Hub and spokes '))or n in ('Axle 0','Axle 1'):continue
        new.append((n,v+np.array(moves.get(n,proposal.get('cabin_view_ray_translation',[0,0,0]))),f))
    new.extend((n,v@rotation.T+translation,f)for n,v,f in wreck if n in proposal['import_nodes'])
    lo=np.array([1020,750]);shape=(220,350)
    def raster(objects):
        depth=np.full(shape,-np.inf);owners=np.full(shape,-1,dtype=int)
        for index,(name,v,faces)in enumerate(objects):
            p=np.c_[v[:,0],v[:,2]*SIN-v[:,1]*COS]-lo;d=v[:,2]*COS+v[:,1]*SIN
            for face in faces:
                t=p[face];lower=np.maximum(np.ceil(t.min(0)).astype(int),[0,0]);upper=np.minimum(np.floor(t.max(0)).astype(int),[shape[1]-1,shape[0]-1])
                if (lower>upper).any():continue
                a=t[0];b=t[1]-a;c=t[2]-a;det=b[0]*c[1]-b[1]*c[0]
                if abs(det)<1e-10:continue
                yy,xx=np.mgrid[lower[1]:upper[1]+1,lower[0]:upper[0]+1];q=np.stack([xx-a[0],yy-a[1]],axis=-1);u=(q[:,:,0]*c[1]-q[:,:,1]*c[0])/det;w=(b[0]*q[:,:,1]-b[1]*q[:,:,0])/det;z=(1-u-w)*d[face[0]]+u*d[face[1]]+w*d[face[2]];keep=(u>=-1e-6)&(w>=-1e-6)&(u+w<=1+1e-6)&(z>depth[yy,xx]);depth[yy[keep],xx[keep]]=z[keep];owners[yy[keep],xx[keep]]=index
        return owners,depth
    before,before_depth=raster(initial);after,after_depth=raster(new);gear=np.isin(after,[i for i,(n,_,_)in enumerate(new)if n in proposal['import_nodes']or n in moves]);oldbody=np.isin(before,[i for i,(n,_,_)in enumerate(initial)if not n.startswith(('Wheel rim ','Hub and spokes ','Axle '))]);occluded=gear&oldbody;newcoverage=gear&(before<0)
    contract=json.loads((LIB/scope['contract']['path']).read_text());owner=next(e for e in contract['native']['elements']if e['id']=='target31');frame=owner['frames'][0];srcpath=LIB/frame['path'];assert hashlib.sha256(srcpath.read_bytes()).hexdigest()==frame['sha256'];source=Image.open(srcpath).convert('RGBA');canvas=Image.new('RGBA',(shape[1],shape[0]));offset=np.array(owner['display_position'])+frame['offset']-lo;canvas.alpha_composite(source,tuple(offset));alpha=np.asarray(canvas)[:,:,3]>0
    roles_path=OUT/'initial-source-ownership-v1';roles_receipt=json.loads((roles_path/'root-staging.json').read_text())
    for pin in roles_receipt['files']:assert hashlib.sha256((roles_path/pin['file']).read_bytes()).hexdigest()==pin['sha256']
    roles={name:np.array(Image.open(roles_path/f'{name}-mask.png').convert('L'))[lo[1]:lo[1]+shape[0],lo[0]:lo[0]+shape[1]]>0 for name in ('roof','fore_platform','cabin_walls')}
    protected_counts={name:int((gear&mask).sum())for name,mask in roles.items()}
    raw=(LIB/scope['family']['physical']['initial'][0]['model']).read_bytes();size=struct.unpack_from('<I',raw,12)[0];doc=json.loads(raw[20:20+size]);sources={n['name']:n.get('extras',{}).get('source_node')for n in doc['nodes']};assignments=json.loads((roles_path/'source-masks.json').read_text())['projections']['exterior']['assignments'];indices={a['source_node']:a['mask_indices']for a in assignments};role_order=['roof','fore_platform','cabin_walls'];baseline_owned=np.zeros(shape,bool)
    for i,(name,_,_)in enumerate(initial):
        for role_index in indices[sources[name]]:
            if role_index<3:baseline_owned|=(before==i)&roles[role_order[role_index]]
    baseline_lost=gear&baseline_owned
    _,gear_depth=raster([o for o in new if o[0]in proposal['import_nodes']]);_,body_depth=raster([o for o in new if o[0]not in proposal['import_nodes']]);placement_trials=[]
    for dy in range(-4,5):
        for dx in range(-4,5):
            shifted=np.roll(gear_depth,(dy,dx),(0,1))+dy*COS/SIN
            if dy>0:shifted[:dy,:]=-np.inf
            if dy<0:shifted[dy:,:]=-np.inf
            if dx>0:shifted[:,:dx]=-np.inf
            if dx<0:shifted[:,dx:]=-np.inf
            visible=np.isfinite(shifted)&(shifted>body_depth);delta=[dx,0,dy/SIN]
            placement_trials.append(dict(screen_shift=[dx,dy],world_translation=delta,world_distance=float(np.linalg.norm(delta)),baseline_owned_overlap=int((visible&baseline_owned).sum()),role_overlap=int((visible&roles['cabin_walls']).sum())))
    placement_trials.sort(key=lambda r:(r['baseline_owned_overlap'],r['world_distance']))
    (folder/'small-placement-precheck.json').write_text(json.dumps(dict(status='Ground-plane running-gear translation precheck only; bearings/contact must follow accepted trial',trials=placement_trials),indent=2)+'\n')
    baseline_loss_nodes={name:int((baseline_lost&(before==i)).sum())for i,(name,_,_)in enumerate(initial)if (baseline_lost&(before==i)).any()}
    protected=gear&roles['cabin_walls'];ys,xs=np.nonzero(protected);staged=Image.open(roles_path/'source.png').convert('RGBA').crop((lo[0],lo[1],lo[0]+shape[1],lo[1]+shape[0]));original=np.asarray(canvas);reviewed=np.asarray(staged)
    exact=int(np.all(original[protected]==reviewed[protected],axis=1).sum());native_opaque=int((protected&alpha).sum())
    detail=Image.new('RGB',(shape[1]*3*2,shape[0]*2),(15,25,43))
    marked=canvas.copy();marked_array=np.array(marked);marked_array[protected]=[255,30,180,255];marked=Image.fromarray(marked_array)
    for col,im in enumerate((canvas,staged,marked)):
        im=im.resize((shape[1]*2,shape[0]*2),Image.Resampling.NEAREST);detail.paste(im,(col*shape[1]*2,0),im)
    detail.save(folder/'protected-pixels-native-staged-overlay.png')
    (folder/'protected-pixel-samples.json').write_text(json.dumps(dict(count=len(xs),native_opaque=native_opaque,exact_rgba_match=exact,screen_pixels=np.c_[xs+lo[0],ys+lo[1]].tolist(),native_rgba=original[protected].tolist(),staged_rgba=reviewed[protected].tolist()),indent=2)+'\n')
    changed=Image.new('RGBA',canvas.size);pixels=np.zeros((shape[0],shape[1],4),dtype=np.uint8);pixels[gear]=[70,170,255,160];pixels[occluded]=[255,70,50,255];pixels[newcoverage]=[245,190,50,200];changed=Image.fromarray(pixels);base=Image.new('RGBA',canvas.size,(15,25,43,255));base.alpha_composite(canvas);base.alpha_composite(changed);base.resize((shape[1]*3,shape[0]*3),Image.Resampling.NEAREST).save(folder/'source-visibility-diagnostic.png')
    report=dict(baseline_receiver_owned_pixels_covered=int(baseline_lost.sum()),baseline_receiver_loss_nodes=baseline_loss_nodes,proposed_gear_over_protected_role_pixels=protected_counts,source_role_receipt_sha256=hashlib.sha256((roles_path/'root-staging.json').read_bytes()).hexdigest(),status='PRIVATE source-camera visibility diagnostic; initial geometry change requires review',source_sha256=frame['sha256'],visible_new_gear_pixels=int(gear.sum()),previously_uncovered_pixels=int(newcoverage.sum()),previous_cabin_geometry_occluded_pixels=int(occluded.sum()),previous_cabin_and_source_alpha_occluded_pixels=int((occluded&alpha).sum()),occluded_cabin_nodes={n:int((occluded&alpha&(before==i)).sum())for i,(n,_,_)in enumerate(initial)if (occluded&alpha&(before==i)).any()},source_opaque_pixels_under_gear=int((gear&alpha).sum()),legend={'blue':'Visible proposed running gear','yellow':'New geometry outside frozen initial silhouette','red':'Proposed gear now in front of frozen initial cabin geometry'},limits=['Source alpha includes ground and actors; overlap does not prove wheel or cabin artwork ownership.','Triangle depth raster ignores filtered opacity; all reviewed cart surfaces are treated opaque.','No source artwork or material was modified.'])
    (folder/'source-visibility.json').write_text(json.dumps(report,indent=2)+'\n');print(report)
if __name__=='__main__':main()
