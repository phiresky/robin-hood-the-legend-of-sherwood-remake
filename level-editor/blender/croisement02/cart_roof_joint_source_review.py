"""Draw fresh independent source observations beside a private roof-module pose."""
import argparse,json
import numpy as np
from PIL import Image,ImageDraw
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,load
from cart_panel_surface_points import BASIS

def main():
 p=argparse.ArgumentParser();p.add_argument('--side',type=int,required=True);args=p.parse_args();root=OUT/'south-cart';folder=root/f'roof-post-side-{args.side}-joint-fit-v1';report=json.loads((folder/'report.json').read_text());pose=report['rows'][0];m=json.loads((root/'canopy-structural-cut-v4/manifest.json').read_text());objects=load(dict(model=str((root/'canopy-structural-cut-v4/candidate.glb').resolve()),model_sha256=m['model_sha256'],position=m['position']));pivot=np.array(report['pivot']);hinge=np.array(report['hinge_world']);axis=hinge[1]-hinge[0];axis/=np.linalg.norm(axis);body=Rotation.from_quat(pose['rotation']);joint=Rotation.from_rotvec(axis*pose['panel_angle_radians']);origin=np.array([903,690]);fresh=json.loads((OUT.parent/'cart78-independent-rim-retrace-oct20-v1/observations.json').read_text());raw=Image.open(root/'independent-observation-input-oct20-v1/native/frame-078.png').convert('RGBA');im=Image.new('RGBA',raw.size,'#122337');im.alpha_composite(raw);scale=6;im=im.resize((raw.width*scale,raw.height*scale),Image.Resampling.NEAREST);draw=ImageDraw.Draw(im)
 def project(v,moving=False):
  if moving:v=joint.apply(v-hinge[0])+hinge[0]
  return (body.apply(v-pivot)@BASIS.T)[:,:2]+pose['projected_pivot']
 def line(v,color):draw.line([tuple((p-origin)*scale)for p in v],fill=color,width=2)
 fv=next(v for n,v,f in objects if n=='Physical window frame');uv=fv@BASIS.T;front=[]
 for xy in [[1048,872],[1059,880],[1050,893],[1034,884],[1047,875],[1056,881],[1049,889],[1038,883]]:
  ids=np.where(np.linalg.norm(uv[:,:2]-xy,axis=1)<.002)[0];front.append(fv[ids[np.argmax(uv[ids,2])]])
 rim=project(np.array([(front[i]+front[i+4])/2 for i in range(4)]),True);line(np.vstack([rim,rim[0]]),'#00ffff')
 for n,v,f in objects:
  if n not in ['Wheel 0 1','Wheel 71.1439847602045 1']:continue
  uv=project(v);ring=uv[ConvexHull(uv).vertices];line(np.vstack([ring,ring[0]]),'#00ffff')
 for turn in fresh['turns']:
  box=np.array(turn['plausible_center_box'])*scale;draw.rectangle(tuple(box),outline='#ff66cc',width=1)
 for arc in fresh['edge_samples']:
  for x,y in arc['sprite_samples']:draw.ellipse((x*scale-2,y*scale-2,x*scale+2,y*scale+2),fill='#ff66cc')
 line(project(hinge),'#66ff66');im.crop((120*scale,105*scale,265*scale,215*scale)).save(folder/'source-overlay.png');(folder/'source-overlay.json').write_text(json.dumps(dict(rim_map=rim.tolist(),limits=['Cyan is projected model front rim and wheel outlines; pink is fresh source turn boxes and supported band samples.','No pink closed source curve or material-point correspondence is invented. Green is hypothesized contact axis.','Projection diagram only; no saved-material render, occlusion or collision qualification.']),indent=2)+'\n')
if __name__=='__main__':main()
