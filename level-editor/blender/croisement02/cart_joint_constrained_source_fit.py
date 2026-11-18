"""Fit source evidence under explicit terminal support-axis articulation hypotheses."""
import argparse,hashlib,json,sys
import numpy as np
from scipy.ndimage import gaussian_filter,map_coordinates
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation
from PIL import Image
from cart_motion_glb_survey import OUT,LIB,ROOT,load
from cart_panel_surface_points import visible_points,BASIS


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--pool',required=True);args=parser.parse_args()
    root=OUT/'south-cart'
    scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0]
    meshes={n:(v,f) for n,v,f in load(scope['family']['physical']['applied'][0])}
    cm=json.loads((root/'canopy-structural-cut-v4/manifest.json').read_text())
    canopy={n:(v,f) for n,v,f in load(dict(model=str((root/'canopy-structural-cut-v4/candidate.glb').resolve()),model_sha256=cm['model_sha256'],position=cm['position']))}
    meshes['Tipped barrel canopy shell']=canopy['Tipped barrel canopy shell']
    panel=json.loads((root/'window-panel-motion-early-v2/manifest.json').read_text())
    owner=next(o for o in json.loads((LIB/scope['contract']['path']).read_text())['native']['elements'] if o['id']=='target31')
    frames=[73,75,78,81,84,87]
    images={}
    for frame in frames+[99]:
        f=owner['frames'][frame];path=LIB/f['path']
        assert hashlib.sha256(path.read_bytes()).hexdigest()==f['sha256']
        im=np.array(Image.open(path).convert('RGBA'))
        images[frame]=(gaussian_filter(im[:,:,:3].mean(2),.6),im[:,:,3]/255.,np.array(owner['display_position'])+f['offset'])
    groups={}
    for name,parts,box in [('panel',set(panel['parts']),(1030,867,1065,899)),('canopy',{'Tipped barrel canopy shell'},(1000,820,1160,970))]:
        points,screen,_=visible_points([(n,v,f)for n,(v,f)in meshes.items()],parts,box,2)
        g,a,o=images[99];xy=screen-o;keep=map_coordinates(a,[xy[:,1],xy[:,0]],order=1)>.98
        points,screen=points[keep],screen[keep];xy=screen-o
        values=map_coordinates(g,[xy[:,1],xy[:,0]],order=1)
        groups[name]=(points,(values-values.mean())/max(values.std(),1))
        assert len(points)>40
    dest=root/'joint-constrained-source-fit-v1';dest.mkdir(exist_ok=False)
    sys.path.insert(0,str(ROOT/'level-editor/refinement'))
    import render_slots
    render_slots.acquire(directory=args.pool)
    rows=[]
    for first,last in [(0,1),(1,2),(2,3),(3,0)]:
        start=meshes[f'Broken panel support joint {first}'][0].mean(0)
        end=meshes[f'Broken panel support joint {last}'][0].mean(0)
        axis=end-start;axis/=np.linalg.norm(axis)
        for frame in frames:
            key=next(k for k in panel['keys']if k['native_frame']==frame)
            rotation=Rotation.from_quat(key['rotation']);translation=np.array(key['translation']);g,a,o=images[frame]
            def projections(params,name):
                points=groups[name][0]
                if name=='canopy':points=Rotation.from_rotvec(axis*params[5]).apply(points-start)+start
                posed=(Rotation.from_rotvec(params[:3])*rotation).apply(points-panel['pivot'])+translation+BASIS[:2].T@params[3:5]
                return (posed@BASIS.T)[:,:2]
            def sample(params,name):
                xy=projections(params,name)-o
                val=map_coordinates(g,[xy[:,1],xy[:,0]],order=1)
                alpha=map_coordinates(a,[xy[:,1],xy[:,0]],order=1)
                return val,alpha
            def residual(params):
                values=[]
                for name,(points,reference) in groups.items():
                    val,alpha=sample(params,name)
                    values.extend(((val-val.mean())/max(val.std(),1)-reference)/np.sqrt(len(points)))
                    values.extend(3*(1-alpha)/np.sqrt(len(points)))
                return np.array(values)
            seeds=[]
            for angle in [-60,-30,0,30,60]:
                p=np.zeros(6);p[5]=np.deg2rad(angle);seeds.append(p)
            fits=[least_squares(residual,p,max_nfev=90,diff_step=1e-4,x_scale=[.05,.05,.05,2,2,.1],bounds=([-.4,-.4,-.4,-10,-10,-1.57],[.4,.4,.4,10,10,1.57]))for p in seeds]
            fit=min(fits,key=lambda f:np.sum(f.fun**2));scores={}
            for name in groups:
                val,alpha=sample(fit.x,name);scores[name]=dict(ncc=float(np.corrcoef(val,groups[name][1])[0,1]),opaque_fraction=float(np.mean(alpha>.98)),sample_count=len(val))
            row=dict(native_frame=frame,axis_supports=[first,last],hinge_world=[start.tolist(),end.tolist()],source_sha256=owner['frames'][frame]['sha256'],parameters=fit.x.tolist(),scores=scores,passes_source_gate=all(v['ncc']>=.9 and v['opaque_fraction']>=.98 for v in scores.values()))
            rows.append(row);print(first,last,frame,scores,row['passes_source_gate'],flush=True)
            (dest/'progress.json').write_text(json.dumps(rows,indent=2)+'\n')
    (dest/'report.json').write_text(json.dumps(dict(status='PRIVATE joint-constrained source fit; diagnostic only',rows=rows,panel_model_sha256=panel['model_sha256'],canopy_model_sha256=cm['model_sha256'],limits=['Axes connect retained terminal support-joint centers; no evidence yet establishes which supports release or form a real hinge.','Both groups rotate rigidly and share the chosen hinge axis exactly, without independent ray offsets.','Photometric scores do not establish occlusion, source completeness, ground or other-body contact.','Any passing source hypothesis needs independent saved geometry and temporal contact checks before adoption.','No geometry, texture or canonical animation changed.']),indent=2)+'\n')

if __name__=='__main__':main()
