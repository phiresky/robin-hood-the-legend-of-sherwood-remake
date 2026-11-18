"""Show best joint-constrained hypotheses beside the native source, without edits."""
import hashlib,json
import numpy as np
from PIL import Image,ImageDraw
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,LIB,load
from cart_panel_surface_points import BASIS,visible_points


def main():
    root=OUT/'south-cart';dest=root/'joint-constrained-source-fit-v1'
    report=json.loads((dest/'report.json').read_text())
    scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0]
    meshes={n:(v,f)for n,v,f in load(scope['family']['physical']['applied'][0])}
    cm=json.loads((root/'canopy-structural-cut-v4/manifest.json').read_text())
    canopy={n:(v,f)for n,v,f in load(dict(model=str((root/'canopy-structural-cut-v4/candidate.glb').resolve()),model_sha256=cm['model_sha256'],position=cm['position']))}
    meshes['Tipped barrel canopy shell']=canopy['Tipped barrel canopy shell']
    panel=json.loads((root/'window-panel-motion-early-v2/manifest.json').read_text())
    owner=next(o for o in json.loads((LIB/scope['contract']['path']).read_text())['native']['elements'] if o['id']=='target31')
    groups={}
    for name,parts,box in [('panel',set(panel['parts']),(1030,867,1065,899)),('canopy',{'Tipped barrel canopy shell'},(1000,820,1160,970))]:
        groups[name]=visible_points([(n,v,f)for n,(v,f)in meshes.items()],parts,box,3)[0]
    frames=[73,75,78,81,84,87];box=np.array([1000,780,1160,970]);scale=2;w,h=(box[2:]-box[:2])*scale
    sheet=Image.new('RGB',(w*4,(h+24)*3),(18,27,43));rows=[]
    for index,frame in enumerate(frames):
        row=max((r for r in report['rows']if r['native_frame']==frame),key=lambda r:min(s['ncc']for s in r['scores'].values()))
        rows.append(row);p=np.array(row['parameters']);a,b=np.array(row['hinge_world']);axis=b-a;axis/=np.linalg.norm(axis)
        k=next(k for k in panel['keys']if k['native_frame']==frame);rot=Rotation.from_rotvec(p[:3])*Rotation.from_quat(k['rotation']);translation=np.array(k['translation'])+BASIS[:2].T@p[3:5]
        f=owner['frames'][frame];path=LIB/f['path'];assert hashlib.sha256(path.read_bytes()).hexdigest()==f['sha256']
        canvas=Image.new('RGBA',(1792,1152));canvas.alpha_composite(Image.open(path).convert('RGBA'),tuple(np.array(owner['display_position'])+f['offset']))
        crop=canvas.crop(tuple(box)).resize((w,h),Image.Resampling.NEAREST);bg=Image.new('RGB',(w,h),(18,27,43));bg.paste(crop,mask=crop.getchannel('A'))
        x=index%2*w*2;y=index//2*(h+24);sheet.paste(bg,(x,y+24));overlay=bg.copy();draw=ImageDraw.Draw(overlay)
        for name,color in [('panel',(255,90,120)),('canopy',(60,255,150))]:
            points=groups[name]
            if name=='canopy':points=Rotation.from_rotvec(axis*p[5]).apply(points-a)+a
            points=rot.apply(points-panel['pivot'])+translation
            uv=((points@BASIS.T)[:,:2]-box[:2])*scale
            for q in uv:draw.point(tuple(q),fill=color)
        sheet.paste(overlay,(x+w,y+24));draw=ImageDraw.Draw(sheet);draw.text((x+3,y+3),f'Native {frame}',fill='white');draw.text((x+w+3,y+3),f'Axis {row["axis_supports"]}: panel red / canopy green',fill='white')
    sheet.save(dest/'best-fits-source-review.png')
    (dest/'source-review-selection.json').write_text(json.dumps(dict(rows=rows,criterion='Maximum of minimum per-group NCC; every hypothesis still fails paired gate.',limits=['Overlay samples are regenerated at step3 for legibility; score samples were step2.','Point placement alone does not show occlusion or prove correspondence.']),indent=2)+'\n')

if __name__=='__main__':main()
