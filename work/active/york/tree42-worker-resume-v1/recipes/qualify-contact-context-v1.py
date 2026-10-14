"""Source-aligned vector overlays and support measurements from saved mesh data."""
from pathlib import Path
import json,math,hashlib,html,os
import numpy as np
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';E=L/'contact-context-v1';O=L/'contact-qualification-v1';O.mkdir(exist_ok=False);doc=json.loads((E/'geometry.json').read_text());g=json.loads((L/'root-grounding-input-v1/report.json').read_text());support=set(g['support_sources']);sin=math.sin(math.radians(35));cos=math.cos(math.radians(35));source=R/'level-editor/work/active/york/baseline/covered.png'
def project(p):return (p[0],-p[1]*sin-p[2]*cos)
def height(x,y,t):
 a,b,c=np.asarray(t,float);m=np.array([[b[0]-a[0],c[0]-a[0]],[b[1]-a[1],c[1]-a[1]]]);det=np.linalg.det(m)
 if abs(det)<1e-10:return None
 u,v=np.linalg.solve(m,np.array([x-a[0],y-a[1]]))
 return float(a[2]+u*(b[2]-a[2])+v*(c[2]-a[2])) if u>=-1e-5 and v>=-1e-5 and u+v<=1.00001 else None
rows=[]
for short in ['red-roof-house','rear-gable-house']:
 asset='york-west-market-frontage-'+short;targets=[r for r in doc['rows']if r['asset']==asset and r['target']];assert targets;triangles=[t for r in targets for t in r['triangles']];foot=[];roof=[]
 for t in triangles:
  n=np.cross(np.array(t[1])-t[0],np.array(t[2])-t[0]);n=n/max(np.linalg.norm(n),1e-30)
  if n[2]<-.8:foot.extend(t);foot.append(np.mean(t,axis=0).tolist())
  if .15<n[2]<.98:roof.append(t)
 samples=[]
 for p in sorted(set(tuple(round(float(x),5)for x in p)for p in foot)):
  inferred=[h for t in g['floor_extensions'][asset]['triangles']if(h:=height(p[0],p[1],t))is not None];actual=[{'source':r['source'],'height':h}for r in doc['rows']if r['source']in support for t in r['triangles']if(h:=height(p[0],p[1],t))is not None]
  samples.append({'point':p,'inferred_floor_gap':p[2]-max(inferred)if inferred else None,'actual_saved_support_hits':actual,'actual_support_gap':min((p[2]-h['height']for h in actual),key=abs)if actual else None})
 points=[project(p)for t in triangles for p in t];box=[math.floor(min(p[0]for p in points))-45,math.floor(min(p[1]for p in points))-45,math.ceil(max(p[0]for p in points))+45,math.ceil(max(p[1]for p in points))+45];w,h=box[2]-box[0],box[3]-box[1];href=html.escape(os.path.relpath(source,O));parts=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{w*3}" height="{h*3}" viewBox="{box[0]} {box[1]} {w} {h}"><image href="{href}" x="0" y="0" width="{__import__("PIL.Image",fromlist=["Image"]).open(source).width}" height="{__import__("PIL.Image",fromlist=["Image"]).open(source).height}"/>']
 for row in doc['rows']:
  color='#00ffff'if row in targets else '#4488ff'if row['source']in support else '#ffffff';opacity='.95'if row in targets else '.18'
  for t in row['triangles']:
   pts=[project(p)for p in t]
   if max(p[0]for p in pts)<box[0]or min(p[0]for p in pts)>box[2]or max(p[1]for p in pts)<box[1]or min(p[1]for p in pts)>box[3]:continue
   parts.append('<polygon points="'+' '.join(f'{x:.3f},{y:.3f}'for x,y in pts)+f'" fill="none" stroke="{color}" stroke-opacity="{opacity}" stroke-width=".45"/>')
 for t in g['floor_extensions'][asset]['triangles']:
  parts.append('<polygon points="'+' '.join(f'{x:.3f},{y:.3f}'for x,y in map(project,t))+'" fill="none" stroke="#ff9900" stroke-width=".6" stroke-dasharray="2 2"/>')
 parts.append('</svg>');(O/(short+'-source-overlay.svg')).write_text('\n'.join(parts));rows.append({'asset':asset,'support_inference':g['floor_extensions'][asset]['reason'],'foot_samples':samples,'roof_sloped_triangles':roof,'source_crop':box,'source650_excluded':True,'limitations':'Cyan saved target; faint white saved neighbors; blue actual saved supports; orange dashed inferred support floor. Wire overlay does not remove occluded edges. Eave overhang and neighbor intersection still require visual interpretation.'})
(O/'report.json').write_text(json.dumps({'status':'FOCUSED_SOURCE_AND_SUPPORT_DIAGNOSTIC_PENDING_REVIEW','model_sha256':doc['model_sha256'],'rows':rows,'canonical_writes':False},indent=2)+'\n');print([(r['asset'],len(r['foot_samples']),sum(bool(s['actual_saved_support_hits'])for s in r['foot_samples']))for r in rows])
