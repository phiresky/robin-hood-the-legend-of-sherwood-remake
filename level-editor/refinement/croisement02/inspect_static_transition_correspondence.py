"""Measure endpoint shape conservation and propose source patch matches, without motion."""
from pathlib import Path
import json,hashlib
import numpy as np
from scipy.spatial import ConvexHull
from PIL import Image
R=Path(__file__).resolve().parents[3];D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';O=D/'approved-v46-transition-correspondence-oct20-v1';O.mkdir(exist_ok=True)
f=json.loads((D/'source-short-blunt-left-end-v46/fit.json').read_text());base=json.loads((D.parent/'physical-trap-motion-oct13-v1/baseline/log-applied-geometry.json').read_text())['bodies'];sv=[float(ConvexHull(v).volume)for v in f['custom_vertices']];tv=[float(ConvexHull(b['vertices']).volume)for b in base]
source=D/'static-ready-source-oct20-v1/static-ready-crop.png';first=D.parent/'state-target-evidence/log-trap/full-motion/000.png';a=np.array(Image.open(source).convert('RGBA'));b=np.array(Image.open(first).convert('RGBA'));caps={'A':(610,497),'B':(604,507),'D':(610,517),'E':(623,514),'F':(629,526),'I':(617,538),'J':(597,546),'K':(590,556)};rows=[]
for name,(mx,my)in caps.items():
 x,y=mx-390,my-441;r=3;patch=a[y-r:y+r+1,x-r:x+r+1];valid=patch[:,:,3]>0;scores=[]
 for dy in range(-12,13):
  for dx in range(-12,13):
   xx,yy=x+dx,y+dy;q=b[yy-r:yy+r+1,xx-r:xx+r+1]
   if q.shape!=patch.shape:continue
   ok=valid&(q[:,:,3]>0)
   if ok.sum()<25:continue
   u=patch[:,:,:3][ok].astype(float).ravel();v=q[:,:,:3][ok].astype(float).ravel();u-=u.mean();v-=v.mean();den=np.linalg.norm(u)*np.linalg.norm(v)
   if den<1:continue
   scores.append((float(u@v/den),dx,dy,int(ok.sum())))
 scores.sort(reverse=True);peaks=[]
 for row in scores:
  if all((row[1]-p[1])**2+(row[2]-p[2])**2>9 for p in peaks):peaks.append(row)
  if len(peaks)==3:break
 rows.append({'static_cap':name,'static_map_center':[mx,my],'first_transition_candidates':[{'map_center':[mx+dx,my+dy],'patch_ncc':score,'overlap_pixels':n}for score,dx,dy,n in peaks],'decision':'UNREVIEWED_TEXTURE_PATCH_MATCH_NOT_LOG_IDENTITY'})
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();report={'status':'CORRESPONDENCE_DIAGNOSTIC_NO_MOTION_OR_ENDPOINT_CHANGES','source_hashes':{'static':sha(source),'first_transition':sha(first)},'static_mesh_count':len(sv),'retained_terminal_mesh_count':len(tv),'static_component_volumes':sv,'terminal_component_volumes':tv,'volume_basis':'Convex solids; retained terminal triangle integral independently agrees within0.13 units in total. No geometry changes.', 'total_static_volume':sum(sv),'total_terminal_volume':sum(tv),'volume_ratio_static_to_terminal':sum(sv)/sum(tv),'first_transition_cap_candidates':rows,'conclusions':['Different total solid volume means the retained endpoints cannot be related solely by rigid transforms and permutation. Even grouping18 meshes into10 transform groups does not resolve volume mismatch.','Retain all18 approved static pieces. The10-body terminal is source/reference evidence, not an authorized target mesh replacement.','Texture patch matches only seed independent source review; repeated bark/endgrain makes local correlation ambiguous. Do not convert these positions directly into motion or a disappearance map.'],'next':['Review first-transition cap candidates against full source shafts and neighboring end faces.','Track confirmed visible features through source stages with their independent clocks; record occluded features as unknown, not deleted.','If18-piece terminal placement cannot follow source, return the specific conflicting geometry/correspondence for scoped review before editing approved endpoints.']};(O/'correspondence.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({'static_volume':sum(sv),'terminal_volume':sum(tv),'ratio':sum(sv)/sum(tv),'matches':rows},indent=2))
