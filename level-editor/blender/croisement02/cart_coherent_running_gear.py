"""Place revealed running gear beneath the initial cabin without scaling wheel geometry."""
import argparse,hashlib,json,struct
import numpy as np
from PIL import Image,ImageDraw
from cart_motion_glb_survey import load,OUT,LIB,SIN,COS

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--lifted',action='store_true');parser.add_argument('--placed',action='store_true');parser.add_argument('--supported',action='store_true');args=parser.parse_args()
    assert not args.placed or args.lifted
    assert not args.supported or args.placed
    gear_shift=np.array([3,0,3/SIN])if args.placed else np.zeros(3)
    body_shift=np.array([0,3,3*COS/SIN])if args.lifted else np.zeros(3)
    scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0]
    first=scope['family']['physical']['initial'][0];last=scope['family']['physical']['applied'][0]
    initial=load(first);wreck=load(last);iv={n:v for n,v,_ in initial};wv={n:v for n,v,_ in wreck}
    center=lambda v:(v.min(0)+v.max(0))/2
    a=np.array([center(iv[f'Wheel rim {axle} {side}'])for axle in (0,1)for side in (-1,1)])
    b=np.array([center(wv[f'Wheel {axle} {side}'])for axle in ('0','71.1439847602045')for side in (-1,1)])
    def basis(points):
        length=(points[2]+points[3]-points[0]-points[1])/2;length/=np.linalg.norm(length)
        axle=(points[1]+points[3]-points[0]-points[2])/2;axle/=np.linalg.norm(axle)
        assert abs(length@axle)<1e-4
        normal=np.cross(length,axle);normal/=np.linalg.norm(normal);axle=np.cross(normal,length)
        return np.column_stack([length,axle,normal])
    rotation=basis(a)@basis(b).T
    assert np.allclose(rotation.T@rotation,np.eye(3)) and abs(np.linalg.det(rotation)-1)<1e-8
    target=a.mean(0);target[1]=21;target[2]+=body_shift[2]
    translation=target-rotation@b.mean(0)+gear_shift
    names=[n for n,_,_ in wreck if n.startswith(('Wheel ','Hub ','Full axle '))]
    assert len(names)==10
    transformed=[(n,v@rotation.T+translation,f)for n,v,f in wreck if n in names]
    # The existing cabin remains unchanged; its inferred bearings follow the new axle centers.
    retained=[];bearing_moves=[]
    new_centers=b@rotation.T+translation
    for n,v,f in initial:
        if n.startswith(('Wheel rim ','Hub and spokes '))or n in ('Axle 0','Axle 1'):continue
        if n.startswith('Axle bearing '):
            _,_,axle,side=n.split();index=int(axle)*2+(1 if side=='1'else 0);delta=((new_centers[int(axle)*2]+new_centers[int(axle)*2+1]-a[int(axle)*2]-a[int(axle)*2+1])/2)if args.lifted else new_centers[index]-a[index]
            if args.supported and side=='-1':delta=delta+(a[1]-a[0])/np.linalg.norm(a[1]-a[0])*4
            retained.append((n,v+delta,f));bearing_moves.append(dict(node=n,translation=delta.tolist()))
        else:retained.append((n,v+body_shift,f))
    assert len(bearing_moves)==4 and len({n for n,_,_ in retained+transformed})==29
    folder=OUT/'south-cart'/('coherent-running-gear-v4'if args.supported else'coherent-running-gear-v3'if args.placed else'coherent-running-gear-v2'if args.lifted else'coherent-running-gear-v1');folder.mkdir(exist_ok=True)
    report=dict(status='PRIVATE geometry proposal; initial inferred running gear replaced, source visibility pending',initial_model_sha256=first['model_sha256'],wreck_model_sha256=last['model_sha256'],rotation=rotation.tolist(),translation=translation.tolist(),cabin_view_ray_translation=body_shift.tolist(),running_gear_ground_translation=gear_shift.tolist(),import_nodes=names,bearing_moves=bearing_moves,unchanged_initial_nodes=[n for n,_,_ in retained if not n.startswith('Axle bearing ')],initial_centers=a.tolist(),wreck_centers=b.tolist(),proposed_centers=new_centers.tolist(),wheel_radius=21,initial_wheelbase=float(np.linalg.norm(a[2]-a[0])),fixed_wheelbase=float(np.linalg.norm(b[2]-b[0])),initial_track=float(np.linalg.norm(a[1]-a[0])),fixed_track=float(np.linalg.norm(b[1]-b[0])),minimum_running_gear_height=float(min(v[:,1].min()for _,v,_ in transformed)),limits=['All ten revealed wheel/hub/axle meshes move by one rigid transform; no wheel resizing.','Initial inferred spokes/rims and axles are replaced; inferred bearings move to meet new axles.','Approved source files and cabin mesh payload remain frozen; V2 lifts the cabin3 units with equal-projection depth shift.','Source occlusion, cabin contact, phase appearance and complete breakup still need qualification.'])
    (folder/'proposal.json').write_text(json.dumps(report,indent=2)+'\n')
    allv=np.concatenate([v for _,v,_ in initial+retained+transformed]);screen=lambda v:np.c_[v[:,0],v[:,2]*SIN-v[:,1]*COS]
    bounds=screen(allv);lo=np.floor(bounds.min(0)-10);hi=np.ceil(bounds.max(0)+10);scale=3;size=((hi-lo)*scale).astype(int);sheet=Image.new('RGB',(int(size[0]*2),int(size[1])+30),(15,25,43));draw=ImageDraw.Draw(sheet)
    for column,objects in enumerate([initial,retained+transformed]):
        faces=[]
        for n,v,f in objects:
            p=(screen(v)-lo)*scale+[column*size[0],30];depth=v[:,2]*COS+v[:,1]*SIN;color=(115,182,207)if n in names else(164,168,177)
            for face in f:faces.append((float(depth[face].mean()),[tuple(q)for q in p[face]],color))
        for _,polygon,color in sorted(faces,key=lambda r:r[0]):draw.polygon(polygon,fill=color)
        draw.text((int(column*size[0])+5,5),'Frozen initial / proposed revealed running gear'if column==0 else'Proposal: no wheel resizing',fill='white')
    sheet.save(folder/'native-solid-comparison.png')
    print({k:report[k]for k in ['initial_wheelbase','fixed_wheelbase','initial_track','fixed_track','minimum_running_gear_height']})
if __name__=='__main__':main()
