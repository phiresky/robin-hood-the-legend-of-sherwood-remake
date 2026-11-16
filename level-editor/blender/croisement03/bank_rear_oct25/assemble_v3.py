"""Package rendered source/receiver evidence; performs no synthesis."""
from pathlib import Path
import json,hashlib,shutil
import numpy as np
from PIL import Image
from scipy.ndimage import binary_erosion
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';O=B/'bank052-rear-correction-oct25-v3';V=O/'renders/group-052-rear';E=O/'input';E.mkdir(exist_ok=True)
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
navy=np.array([16,32,51],dtype=np.uint8);sheets={k:np.tile(navy,(1920,1536,1)) for k in ['input','textured','solid','domain']};ms=np.full((1920,1536,4),0,np.uint8);ms[:,:,3]=255;views=[]
rr=json.loads((O/'renders/renders.json').read_text())
for i in range(20):
 F=V if i<8 else O/'supplement-renders/group-052-rear-lower';vi=i if i<8 else i-8
 arrays={k:np.array(Image.open((O/'padded-renders'/('group-052-rear' if i<8 else 'group-052-rear-lower')/f'editable-{vi}.png') if k=='editable' else F/f'{k}-{vi}.png').convert('RGBA')) for k in ['textured','solid','editable']}
 a=arrays['textured'];e=arrays['editable'];cov=a[:,:,3]>0;edit=(e[:,:,:3].min(2)>250)&(e[:,:,3]==255)&(a[:,:,3]==255);edit=binary_erosion(edit,iterations=1)
 if i==0:assert not edit.any(),'original camera must be entirely protected'
 comp=lambda a:np.rint(a[:,:,:3]*(a[:,:,3:]/255)+navy*(1-a[:,:,3:]/255)).astype('uint8')
 tex,sol=comp(a),comp(arrays['solid']);sol=np.where(cov[:,:,None],np.clip(90+sol.astype(float)*.55,0,230),navy).astype('uint8');inp=np.where(edit[:,:,None],sol,tex);dom=inp.copy();dom[edit]=[255,0,255]
 x=(i%4)*384;y=(i//4)*384
 for k,z in [('input',inp),('textured',tex),('solid',sol),('domain',dom)]:sheets[k][y:y+384,x:x+384]=z
 ms[y:y+384,x:x+384,3]=np.where(edit,0,255)
 records=rr['records'] if i<8 else json.loads((O/'supplement-renders/renders.json').read_text())['records'];rec=next(r for r in records if r['view']==vi and r['mode']=='textured');views.append(dict(rec,crop={'left':x,'top':y,'width':384,'height':384},editable_pixels=int(edit.sum()),covered_pixels=int(cov.sum())))
for k,a in sheets.items():Image.fromarray(a).save(E/f'{k}.png')
Image.fromarray(ms).save(E/'mask.png')
refs=json.loads((B/'bank-appearance-oct23-v1/experiment/reference-crops.json').read_text())
for r in refs:shutil.copy2(B/'bank-appearance-oct23-v1/experiment'/r['file'],E/r['file'])
(E/'reference-crops.json').write_text(json.dumps(refs,indent=2)+'\n')
(E/'views.json').write_text(json.dumps({'status':'ROOT_INPUT_REVIEW_REQUIRED_NO_GENERATION','views':views,'layout':{'width':1536,'height':1920},'background_rgb':navy.tolist(),'neutral_receiver_display':'Renderer grayscale remapped to90+0.55*value on covered pixels only, so unlit underside remains visible against navy. This changes only neutral input and lighting-reference display, never saved material/source textures.','source_receiver_report':str(O/'receiver-report.json'),'references':'Same-bank original-source crops052/053/054 only. Generated streaky sheet deliberately not style reference.','protection':'All original-camera visible texels and exact-source material protected; restore locally after synthesis because API may drop mask. Only selected inferred rear atlas texels can change.'},indent=2)+'\n')
(E/'prompt.txt').write_text('Complete only the neutral gray selected hidden stone faces including underside of this bank. Match the supplied original stone references: irregular weathered rock, broken patches of moss, varied horizontal and diagonal stone structure. Use only the exposed rock in references; ignore trees and vegetation occluding the source. No repeated vertical stripes, dragged pixels, uniform curtains, architecture, painted branches, or new geometry. Preserve all textured regions, silhouette, camera framing and navy background. Twenty fixed views of the same object: first8standard views, next8lower orbit views and4level/underside views; top-left is the original game camera and is fully protected. Output exactly1536x1920.\n')
html='<html><body style="background:#102033;color:white;font-family:sans-serif"><h1>Bank052 rear appearance input — no generation yet</h1><p>Original game camera top-left. Top2rows standard8views; bottom3rows supplemental low/level/underside views. Magenta marks editable hidden stone including underside; the entire original camera and exact-source material are protected. Geometry unchanged.</p>'
for k in ['textured','domain','input','solid']:html+=f'<h2>{k}</h2><img src="{k}.png" style="width:100%">'
for r in refs:html+=f'<p>{r["role"]}</p><img src="{r["file"]}">'
html+='<p>Fallback: no mirror/nearest propagation. Uncovered rear retains prior texture, is disclosed and requires additional targeted views if still defective.</p></body></html>'
(E/'index.html').write_text(html)
(E/'freeze.json').write_text(json.dumps({p.name:sha(p) for p in E.iterdir() if p.is_file() and p.name!='freeze.json'},indent=2)+'\n')
print(json.dumps({'editable_by_view':[v['editable_pixels'] for v in views],'gallery':str(E/'index.html')}))
