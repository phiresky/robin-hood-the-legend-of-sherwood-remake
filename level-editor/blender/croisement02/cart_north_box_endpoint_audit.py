"""Compare retained north-box surfaces with visible terminal wood, excluding shadow."""
import argparse,hashlib,json
import numpy as np
from scipy.spatial import ConvexHull
from PIL import Image,ImageDraw
from cart_motion_glb_survey import OUT,LIB,load
from cart_panel_surface_points import BASIS

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--candidate',action='store_true');args=parser.parse_args();root=OUT/'north-cart';dest=root/('box-candidate-source-audit-v1'if args.candidate else 'box-terminal-source-audit-v1');dest.mkdir(exist_ok=False);cp=LIB/'mission-states/croisement02/contracts/Emb09_FoB_JMS-north-cart.json';c=json.loads(cp.read_text());binding=c['families'][0]['physical']['applied'][0]
 if args.candidate:
  manifest=json.loads((root/'box-geometry-candidate-v1/manifest.json').read_text());binding=dict(binding,model=str((root/'box-geometry-candidate-v1/candidate.glb').resolve()),model_sha256=manifest['model_sha256'])
 v,f=next((v,f)for n,v,f in load(binding)if n=='Detached finite box');e=next(e for e in c['native']['elements']if e['id']=='target17');source=e['frames'][99];p=LIB/source['path'];assert hashlib.sha256(p.read_bytes()).hexdigest()==source['sha256'];origin=np.array(e['display_position'])+source['offset'];raw=Image.open(p).convert('RGBA');lo=np.array([1415,315]);hi=np.array([1466,365]);crop=raw.crop(tuple(np.r_[lo-origin,hi-origin]));image=Image.new('RGBA',crop.size,'#122337');image.alpha_composite(crop);image=image.resize((image.width*12,image.height*12),Image.Resampling.NEAREST);draw=ImageDraw.Draw(image);planes=[]
 for level,color in [(0,'#ff5599'),(20,'#00ffff')]:
  pts=np.unique(v[np.abs(v[:,1]-level)<.001],axis=0);uv=(pts@BASIS.T)[:,:2];ring=uv[ConvexHull(uv).vertices];draw.line([tuple((q-lo)*12)for q in np.vstack([ring,ring[0]])],fill=color,width=2);planes.append(dict(height=level,corners_map=ring.tolist()))
 image.save(dest/'retained-top-bottom-source.png');report=dict(status='PRIVATE candidate source projection review'if args.candidate else'Source discrepancy requires scoped resolution before motion',model_sha256=binding['model_sha256'],source_sha256=source['sha256'],planes=planes,visible_top_observation=dict(corners_map=[[1432,322],[1450,322],[1452,337],[1430,337]],placement_uncertainty_px=2,interpretation='Pale wood top boundary; appearance corners, not proven material vertices'),source_track=dict(first_isolated_frame=79,last=99,stops_at=78,known_contamination='Contiguous dark painted shadow below/left is not solid box'),physical=dict(minimum_world_y=float(v[:,1].min()),maximum_world_y=float(v[:,1].max()),endpoint_local_ground_contact_only=True),limits=['Cyan frozen top perimeter; pink frozen base perimeter. Original texture image unmodified.','Candidate remains unapproved; baseline preserved.'if args.candidate else'Endpoint is retained unchanged; this diagnostic does not rescind its approval or authorize replacement.','Ground plane y0 is the model-local authored support, not verified evaluated mission terrain.','A whole rigid motion ending at the retained pose inherits this terminal discrepancy. Fitting shadows as solid would hide the issue.']);(dest/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(planes)
if __name__=='__main__':main()
