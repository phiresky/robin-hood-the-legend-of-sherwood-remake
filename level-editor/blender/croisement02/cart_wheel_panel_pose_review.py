"""Review corrected aperture curves against the source-feasible rigid wheel pose."""
import argparse,json
import numpy as np
from PIL import Image, ImageDraw
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,load
from cart_panel_surface_points import BASIS

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--fit-folder');args=parser.parse_args()
    root=OUT/'south-cart';dest=root/('wheel-panel-pose-review-v1' if not args.fit_folder else args.fit_folder+'/source-review');dest.mkdir(exist_ok=False)
    m=json.loads((root/'canopy-structural-cut-v4/manifest.json').read_text());objects=load(dict(model=str((root/'canopy-structural-cut-v4/candidate.glb').resolve()),model_sha256=m['model_sha256'],position=m['position']))
    wheel_report=json.loads((root/'isolated-wheel-plane-diagnostic-v5/report.json').read_text());pose=wheel_report['rigid_wheel_pair']
    if args.fit_folder:
        fit_report=json.loads((root/args.fit_folder/'report.json').read_text());pose=next(r for r in fit_report['rows'] if r['native_frame']==78)
    q=Rotation.from_quat(pose['rotation']);pivot=np.array(json.loads((root/'corrected-rim-wheel-arc-fit-v1/report.json').read_text())['pivot'])
    raw=Image.open(root/'independent-observation-input-oct20-v1/native/frame-078.png').convert('RGBA');image=Image.new('RGBA',raw.size,'#112437');image.alpha_composite(raw);draw=ImageDraw.Draw(image);origin=np.array([903,690])
    vertices=next(v for n,v,f in objects if n=='Physical window frame');projected=vertices@BASIS.T
    screen_corners=np.array([[1048,872],[1059,880],[1050,893],[1034,884],[1047,875],[1056,881],[1049,889],[1038,883]])
    ends=[]
    for xy in screen_corners:
        ids=np.where(np.linalg.norm(projected[:,:2]-xy,axis=1)<.002)[0];front=vertices[ids[np.argmax(projected[ids,2])]];back=vertices[ids[np.argmin(projected[ids,2])]]
        ends.append(front if args.fit_folder and 'front rim surface' in fit_report.get('rim_model_observation','') else (front+back)/2)
    centerline=np.array([(ends[i]+ends[i+4])/2 for i in range(4)])
    if args.fit_folder and 'hinge_world' in fit_report:
        hinge=np.array(pose.get('hinge_world',fit_report['hinge_world']));axis=hinge[1]-hinge[0];axis/=np.linalg.norm(axis);centerline=Rotation.from_rotvec(axis*pose['panel_angle_radians']).apply(centerline-hinge[0])+hinge[0]
        posed_axis=(q.apply(hinge-pivot)@BASIS.T)[:,:2]+pose['projected_pivot']
        draw.line([tuple(p-origin)for p in posed_axis],fill='#66ff66',width=1)
    model=(q.apply(centerline-pivot)@BASIS.T)[:,:2]+pose['projected_pivot']
    source=next(r for r in json.loads((root/'rim-source-curve-trace-oct20-v1/observations-corrected.json').read_text())['frames'] if r['native_frame']==78)
    target=np.array(source['centerline_map_xy'])
    for points,color in [(model,'#00ffff'),(target,'#ff55ff')]:draw.line([tuple(p-origin)for p in np.vstack([points,points[0]])],fill=color,width=1)
    for n,v,f in objects:
        if n not in ['Wheel 0 1','Wheel 71.1439847602045 1']:continue
        uv=(q.apply(v-pivot)@BASIS.T)[:,:2]+pose['projected_pivot'];ring=uv[ConvexHull(uv).vertices];draw.line([tuple(p-origin)for p in np.vstack([ring,ring[0]])],fill='#00ffff',width=1)
    image.crop((120,110,265,215)).resize((1160,840),Image.Resampling.NEAREST).save(dest/'wheel-panel-source-overlay.png')
    (dest/'report.json').write_text(json.dumps(dict(model_sha256=m['model_sha256'],pose=pose,model_aperture_map_xy=model.tolist(),source_aperture_map_xy=target.tolist(),limits=['Cyan=model, pink=corrected source rim. These are projection diagrams, not rendered visibility proof.','No fixed material-corner correspondence or depth inferred.','A mismatch at one wheel-feasible pose is not proof that every shared-body pose fails.']),indent=2)+'\n')
if __name__=='__main__':main()
