"""Recheck placed overlap against the exact transferred neighboring rock group."""
from pathlib import Path
import sys,json,hashlib,numpy as np
from PIL import Image,ImageDraw
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';H=B/'rocks-completion-oct24-v1';D=B/'rock068-repair-oct25-v1';L=D/'canonical-context';sys.path.insert(0,str(WT/'level-editor/refinement'));from render_slots import acquire,release
pins=json.loads((L/'root-transfer-receipt.json').read_text())['files'];sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
for p,h in pins.items():assert sha(L/p)==h
sc=json.loads((B/'canonical-snapshot-oct25-v2/croisement03.rhlos-map.json').read_text());S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));tr=lambda aid:next([p['transform']['dx'],p['transform']['dz']/C,p['transform']['dy']/S] for p in sc['placements'] if aid in p['assets']);sys.path.insert(0,str(H/'tools'));import scene_render as sr
acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
try:
 rect=[117,684,256,263];neighbor=L/'3d-assets/croisement03/croisement03-group-078/model.glb';imgs=[]
 for p in [L/'3d-assets/croisement03/croisement03-group-068/model.glb',H/'candidates/group-068-v3/model.glb',D/'candidate-v4/model.glb']:
  sr.scene_items=lambda: [('croisement03-group-068',p,np.array(tr('croisement03-group-068'))),('croisement03-group-078',neighbor,np.array(tr('croisement03-group-078')))];imgs.append(sr.render_scene(rect)[0])
 changed=int(np.any(imgs[1]!=imgs[2],axis=2).sum());assert changed==0,changed
 sheet=Image.new('RGB',(1536,560),(28,42,75));draw=ImageDraw.Draw(sheet)
 for i,(im,label) in enumerate(zip(imgs,['Canonical baseline + group078','Candidate v3 + group078','Repaired v4 + group078'])):
  im=Image.fromarray(im).convert('RGBA').resize((512,526),Image.Resampling.NEAREST);sheet.paste(im,(i*512,28),im);draw.text((i*512+5,5),label,fill='white')
 sheet.save(D/'context-comparison.png');(D/'context-check.json').write_text(json.dumps({'status':'EXACT_PLACED_NEIGHBOR_PARITY_PASS','v3_vs_v4_rgba_changed':changed,'rect':rect,'pins':pins,'scope':'Two placed models only; transparent background, no terrain or whole-scene coverage claim. Exact source-front repair remains occluded identically by current group078.'},indent=2)+'\n')
finally:release()
