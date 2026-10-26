"""Measure possible stone continuation behind the exact foreground shrub, without changing models."""
from pathlib import Path
import sys,json,hashlib,numpy as np
from PIL import Image
from matplotlib.path import Path as Poly
from scipy.spatial import ConvexHull
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';D=B/'rock068-repair-oct25-v1';H=B/'rocks-completion-oct24-v1';O=D/'occluded-body-scope-v18';O.mkdir(exist_ok=True);sys.path.insert(0,str(WT/'level-editor/refinement'));from render_slots import acquire,release
acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
try:
 sys.path.insert(0,str(H/'tools'));import scene_render as sr
 scene=json.loads((B/'canonical-snapshot-oct25-v2/croisement03.rhlos-map.json').read_text());p=next(p for p in scene['placements'] if 'croisement03-group-078' in p['assets'])['transform'];S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));model=D/'canonical-context/3d-assets/croisement03/croisement03-group-078/model.glb';sr.scene_items=lambda:[('croisement03-group-078',model,np.array([p['dx'],p['dz']/C,p['dy']/S]))];rect=[117,684,256,263];rgba,owner,depth,ids=sr.render_scene(rect);yy,xx=np.indices(owner.shape);points=np.c_[(xx+rect[0]+.5).ravel(),(yy+rect[1]+.5).ravel()];loops=json.loads((D/'vector-simple-v11/contours.json').read_text())['building-068']['loops'];mask=np.zeros(owner.shape,bool);hullmask=mask.copy()
 for loop in loops:
  v=np.array(loop);mask|=Poly(v).contains_points(points).reshape(mask.shape);hullmask|=Poly(v[ConvexHull(v).vertices]).contains_points(points).reshape(mask.shape)
 candidates=hullmask&~mask;occluded=candidates&(owner>=0);unsupported=candidates&(owner<0);height=(depth*S-(yy+rect[1]+.5)*C)*C;np.savez_compressed(O/'scope.npz',observed=mask,hull=hullmask,neighbor=owner>=0,occluded_candidate=occluded,unsupported_candidate=unsupported,neighbor_height=height)
 out=np.full((*mask.shape,3),[25,48,67],dtype=np.uint8);out[mask]=[170,170,170];out[occluded]=[70,200,110];out[unsupported]=[220,70,70];Image.fromarray(out).resize((768,789)).save(O/'scope.png');Image.fromarray(rgba).save(O/'neighbor.png');report={'status':'READ_ONLY_OCCLUSION_SCOPE_NOT_GEOMETRY_APPROVAL','observed_stone_pixels':int(mask.sum()),'coarse_convex_envelope_gaps':int(candidates.sum()),'gaps_occluded_by_exact078':int(occluded.sum()),'gaps_without078_support':int(unsupported.sum()),'neighbor_model_sha256':hashlib.sha256(model.read_bytes()).hexdigest(),'color_key':{'gray':'existing observed068 domain','green':'envelope gap covered by actual078','red':'envelope gap without078 coverage'},'note':'Coverage alone does not authorize hull extension. New stone must remain below actual078 depth and use source-supported body shape. Red regions cannot be filled without further evidence.'};(O/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(report)
finally:release()
