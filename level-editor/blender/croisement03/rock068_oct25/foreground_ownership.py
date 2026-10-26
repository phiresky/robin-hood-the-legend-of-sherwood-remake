"""Classify artwork occluded by the actual foreground shrub before protecting texture observations."""
from pathlib import Path
import sys,json,hashlib,numpy as np
from PIL import Image
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';D=B/'rock068-repair-oct25-v1';O=D/'foreground078-ownership-v1';O.mkdir(exist_ok=True);sys.path.insert(0,str(WT/'level-editor/refinement'));from render_slots import acquire,release
acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
try:
 sys.path.insert(0,str(B/'rocks-completion-oct24-v1/tools'));import scene_render as sr
 sc=json.loads((B/'canonical-snapshot-oct25-v2/croisement03.rhlos-map.json').read_text());S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));items=[]
 for aid,path in [('croisement03-group-068',D/'rock069-solid-v25/model.glb'),('croisement03-group-078',D/'canonical-context/3d-assets/croisement03/croisement03-group-078/model.glb')]:
  p=next(p for p in sc['placements'] if aid in p['assets'])['transform'];items.append((aid,path,np.array([p['dx'],p['dz']/C,p['dy']/S])))
 sr.scene_items=lambda:items;rect=[117,684,256,263];rock,_,rd,_=sr.render_scene(rect,only={'croisement03-group-068'});node,nodeids=sr.render_scene.nodes;node=node.copy();shrub,_,sd,_=sr.render_scene(rect,only={'croisement03-group-078'});cover=(rock[:,:,3]>0)&(shrub[:,:,3]>0)&(sd>rd+1e-5);rows=[]
 for i,name in enumerate(nodeids):
  mask=node==i;rows.append({'node':name,'native_rock_only_pixels':int(mask.sum()),'occluded_by078_pixels':int((mask&cover).sum()),'remaining_visible_pixels':int((mask&~cover).sum())})
 visible_shrub=(shrub[:,:,3]>0)&(sd>rd);original=rock.copy();original[visible_shrub]=shrub[visible_shrub];test=rock.copy();test[cover]=[127,127,127,255];test[visible_shrub]=shrub[visible_shrub];assert np.array_equal(original,test)
 overlay=rock.copy();overlay[cover]=[70,180,255,255];Image.fromarray(overlay).resize((768,789)).save(O/'occluded-source-art.png');Image.fromarray(original).resize((768,789)).save(O/'original-camera-with078.png');np.savez_compressed(O/'ownership.npz',occluded=cover,node=node,nodeids=np.array(nodeids),rock_depth=rd,shrub_depth=sd,rect=rect);report={'status':'SOURCE_OWNERSHIP_DIAGNOSTIC_NO_TEXTURE_MUTATION','models':{str(path):hashlib.sha256(path.read_bytes()).hexdigest() for _,path,_ in items},'rows':rows,'occluded_pixels':int(cover.sum()),'known_art_replacement_under078_native_changes':int(np.any(original!=test,axis=2).sum()),'interpretation':'Blue source-facing artwork is behind actual foreground078 and must not be treated as an observed stone or ground texture merely because it appears in the projected atlas. Actual visible rock/ground pixels remain protected.','scope':'One original camera, exact candidate and current078 geometry. Atlas-domain receiver/input mapping and other occluders still require separate checks.'};(O/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(report)
finally:release()
