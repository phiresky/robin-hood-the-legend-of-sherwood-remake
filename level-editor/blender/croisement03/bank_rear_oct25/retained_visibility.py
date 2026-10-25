"""Freeze a semantic diagnostic for retained inferred texels, without modifying models."""
from pathlib import Path
import json,numpy as np
from PIL import Image
WT=Path(__file__).resolve().parents[4];O=WT/'level-editor/work/active/croisement03/recovery-oct12-v1/bank052-rear-correction-oct25-v3';D=O/'retained-visibility-v1';D.mkdir(exist_ok=False)
z=np.load(O/'receiver-samples.npz');q=np.load(O/'supplement-direct-hit.npz');x,y=z['x'],z['y'];eligible=q['eligible'];prov=np.array(Image.open(O/'candidate/provenance.png'));guard=np.array(Image.open(O/'candidate-v2/additional-native-guard.png'))>0
if guard.ndim==3:guard=guard[:,:,0]
if prov.ndim==3:prov=prov[:,:,0]
filled=(prov[y,x]==180)&~guard[y,x];retained=eligible&~filled;unseen=retained&q['remaining'];sourceguard=retained&guard[y,x];fringe=retained&~unseen&~sourceguard
assert int(retained.sum())==67021
atlas=np.zeros((1024,1024,3),np.uint8)
classes={'filled':(filled,(0,255,0)),'retained_not_firsthit_20_views':(unseen,(0,255,255)),'retained_direct_but_unsupported':(fringe,(255,0,255)),'restored_native_guard':(sourceguard,(255,255,0))}
for name,(sel,color) in classes.items():atlas[y[sel],x[sel]]=color
Image.fromarray(atlas).save(D/'semantic.png')
spec=json.loads((O/'render-spec.json').read_text());t=spec['targets'][0];t['semantic']={k:str(D/'semantic.png') for k in t['semantic']};supp=json.loads((O/'supplement-render-spec.json').read_text()) if (O/'supplement-render-spec.json').exists() else None
(D/'standard-spec.json').write_text(json.dumps(spec,indent=2)+'\n')
(D/'classification.json').write_text(json.dumps({'counts':{k:int(v[0].sum()) for k,v in classes.items()},'colors':{k:v[1] for k,v in classes.items()},'note':'Unseen in finite tested directions is not proof of internal enclosure. Semantic renders quantify exterior visibility at saved camera resolution.'},indent=2)+'\n')
print(D)
