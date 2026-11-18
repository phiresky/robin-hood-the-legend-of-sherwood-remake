"""Track reviewed cap-region appearance without asserting rigid log identities.

Per-channel normalized correlation at four patch sizes and a reverse match expose
ambiguity. These diagnostics never adopt the superseded body/course assignment.
"""
from pathlib import Path
import json,hashlib
import numpy as np
from PIL import Image
ROOT=Path(__file__).resolve().parents[3];D=ROOT/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';T=D/'source-cap-correspondence-input-oct20-v1';O=D/'source-correspondence-diagnosis-v1';O.mkdir(exist_ok=True)
for row in json.loads((T/'transfer.json').read_text())['files']:assert hashlib.sha256((T/row['destination']).read_bytes()).hexdigest()==row['sha256']
trace=json.loads((T/'source-trace.json').read_text());paths=[D.parent/f'state-target-evidence/log-trap/full-motion/{tick:03}.png'for tick in (0,3)];assert hashlib.sha256(paths[0].read_bytes()).hexdigest()==trace['source_sha256'];images=[np.asarray(Image.open(p).convert('RGBA'))for p in paths]
def match(a,b,center,radius):
 x,y=center;template=a[y-radius:y+radius+1,x-radius:x+radius+1,:3].astype(float);template-=template.mean(axis=(0,1));rows=[]
 for dy in range(-12,13):
  for dx in range(-12,13):
   patch=b[y+dy-radius:y+dy+radius+1,x+dx-radius:x+dx+radius+1,:3].astype(float)
   if patch.shape!=template.shape:continue
   patch-=patch.mean(axis=(0,1));den=np.linalg.norm(template)*np.linalg.norm(patch)
   if den:rows.append({'offset':[dx,dy],'correlation':float((template*patch).sum()/den)})
 return sorted(rows,key=lambda row:-row['correlation'])[:3]
rows=[]
for obs in trace['observations']:
 if obs['confidence']!='visible cap region':continue
 center=obs['source_image_xy'];matches=[{'patch_width':2*r+1,'best':match(images[0],images[1],center,r)}for r in (2,3,4,5)];offset=np.array(matches[1]['best'][0]['offset']);reverse=match(images[1],images[0],(np.array(center)+offset).tolist(),3);error=float(np.linalg.norm(offset+reverse[0]['offset']));rows.append({'cap':obs['id'],'source_center':center,'matches':matches,'reverse_7px':reverse,'forward_backward_error':error,'interpretation':'Appearance hypothesis only; not a verified body identity or constraint'})
report={'status':'SOURCE_APPEARANCE_CORRESPONDENCE_DIAGNOSTIC','source_hashes':[hashlib.sha256(p.read_bytes()).hexdigest()for p in paths],'rows':rows,'limits':['Cap regions include manual uncertainty; changing lighting/occlusion may defeat patch matching.','Superseded body/course mapping is deliberately unused.','Candidate matches require visual review and individual visible-surface ownership before fitting.']};(O/'cap-tracking-forward-backward.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps([{'cap':r['cap'],'forward':r['matches'][1]['best'][0],'reverse':r['reverse_7px'][0],'error':r['forward_backward_error']}for r in rows]))
