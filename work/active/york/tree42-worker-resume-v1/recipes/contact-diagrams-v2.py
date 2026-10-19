"""Geometric diagnostic plots from saved mesh vertices; not rendered material approval."""
from pathlib import Path
import json,math,collections
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import PolyCollection,LineCollection
from PIL import Image
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';G=json.loads((L/'contact-context-v2/geometry.json').read_text());Q=L/'contact-qualification-v2';support=set(json.loads((L/'root-grounding-input-v1/report.json').read_text())['support_sources']);report=json.loads((Q/'report.json').read_text());source=Image.open(R/'level-editor/work/active/york/baseline/covered.png');s=math.sin(math.radians(35));c=math.cos(math.radians(35));eaves=[]
for result in report['rows']:
 asset=result['asset'];short=asset.removeprefix('york-west-market-frontage-');targets=[r for r in G['rows']if r['asset']==asset and r['target']];box=result['source_crop'];fig,ax=plt.subplots(figsize=(8,8));ax.imshow(source,origin='upper');ax.set_xlim(box[0],box[2]);ax.set_ylim(box[3],box[1]);ax.set_aspect('equal');ax.set_title(short+' — original art + saved geometry\ncyan target, faint white neighbors; hidden edges remain shown')
 for r in G['rows']:
  lines=[]
  for t in r['triangles']:
   pts=[(p[0],-p[1]*s-p[2]*c)for p in t];lines.append(pts+[pts[0]])
  ax.add_collection(LineCollection(lines,colors='#00ffff'if r in targets else '#ffffff',linewidths=.6 if r in targets else .3,alpha=.85 if r in targets else .12))
 fig.savefig(Q/(short+'-source-overlay.png'),dpi=150,bbox_inches='tight');plt.close(fig)
 for r in targets:
  edges=collections.defaultdict(list)
  for t in r['triangles']:
   t=np.array(t);normal=np.cross(t[1]-t[0],t[2]-t[0]);normal/=max(np.linalg.norm(normal),1e-20)
   for a,b in [(0,1),(1,2),(2,0)]:edges[tuple(sorted([tuple(np.round(t[a],4)),tuple(np.round(t[b],4))]))].append(normal.tolist())
  flush=[]
  for edge,normals in edges.items():
   if any(.15<n[2]<.98 for n in normals)and any(abs(n[2])<.15 for n in normals):flush.append({'endpoints':edge,'adjacent_normals':normals,'interpretation':'Sloped roof directly shares wall edge: no separate overhang or fascia at this seam.'})
  eaves.append({'asset':asset,'source':r['source'],'roof_wall_shared_edges':flush})
 # Two bounded geometry-only obliques include actual saved neighboring/support surfaces.
 allpts=np.array([p for r in targets for t in r['triangles']for p in t]);center=(allpts.min(0)+allpts.max(0))/2
 for label,az in [('ne',45),('nw',-45)]:
  a=math.radians(az);eye=np.array([math.sin(a)*math.cos(math.radians(25)),-math.cos(a)*math.cos(math.radians(25)),math.sin(math.radians(25))]);right=np.cross(eye,[0,0,1]);right/=np.linalg.norm(right);up=np.cross(right,eye);polys=[]
  for r in G['rows']:
   for t in r['triangles']:
    v=np.array(t)-center;xy=np.stack((v@right,v@up),axis=1);depth=float(np.mean(v@eye));color='#3bbdc8'if r in targets else '#608c45'if r['source']in support else '#bbbbb4';polys.append((depth,xy,color))
  polys.sort(key=lambda p:p[0]);fig,ax=plt.subplots(figsize=(9,7));ax.add_collection(PolyCollection([p[1]for p in polys],facecolors=[p[2]for p in polys],edgecolors='#333333',linewidths=.25));v=allpts-center;xy=np.stack((v@right,v@up),axis=1);lo=xy.min(0)-45;hi=xy.max(0)+45;ax.set_xlim(lo[0],hi[0]);ax.set_ylim(lo[1],hi[1]);ax.set_aspect('equal');ax.set_facecolor('#fff');ax.set_title(short+' — saved geometry oblique '+label.upper()+'\ncyan target, green actual supports, gray neighbors; source650 excluded');fig.savefig(Q/(short+'-oblique-'+label+'.png'),dpi=150,bbox_inches='tight');plt.close(fig)
(Q/'eave-structure.json').write_text(json.dumps({'status':'EAVE_STRUCTURE_DIAGNOSTIC_NOT_APPROVAL','rows':eaves,'limitation':'Plots use saved triangles and painter depth order, not the production renderer; intersections/source consistency need review.'},indent=2)+'\n');print('CONTACT_DIAGRAMS_READY')
