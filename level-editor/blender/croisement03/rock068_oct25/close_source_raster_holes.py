"""Close four ownership-raster cracks supported by the retained mask and native artwork."""
from pathlib import Path
import json,hashlib,numpy as np
from PIL import Image
from matplotlib.path import Path as Poly
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';D=B/'rock068-repair-oct25-v1';O=D/'vector-quality-v10';O.mkdir(exist_ok=True);source=D/'root-native-mask-context-v1';context=json.loads((source/'context.json').read_text());maskinfo=next(m for m in context['masks'] if m['index']==92);maskpath=source/'masks'/maskinfo['png'];assert hashlib.sha256(maskpath.read_bytes()).hexdigest()==maskinfo['sha256'];mask=np.array(Image.open(maskpath));z=np.load(B/'rocks-completion-oct24-v1/candidates/group-068-v3/domains.npz');contours=json.loads((D/'vector-domain-v9/contours.json').read_text());row=contours['building-068'];negative=[];kept=[]
for loop in row['loops']:
 p=np.array(loop);q=np.roll(p,-1,axis=0);area=.5*np.sum(p[:,0]*q[:,1]-p[:,1]*q[:,0]);(negative if area<0 else kept).append(loop)
assert len(negative)==4 and all(len(p)==4 for p in negative);row['loops']=kept;expected=z['building-068__R'].copy()
for x,y in context['points']:
 assert mask[y-maskinfo['box_top_left'][1],x-maskinfo['box_top_left'][0]]==255;assert not expected[y,x];expected[y,x]=True
y,x=np.indices(expected.shape);points=np.c_[x.ravel()+.5,y.ravel()+.5];inside=np.zeros(expected.size,bool)
for loop in kept:inside ^= Poly(np.vstack([loop,loop[0]])).contains_points(points)
assert np.array_equal(inside,expected.ravel());row.update(source_supported_closed_holes=context['points'],body_pixels=int(expected.sum()),coverage_changed_pixels=4)
(O/'contours.json').write_text(json.dumps(contours,indent=2)+'\n');(O/'source-hole-decision.json').write_text(json.dumps({'scope':'Close exactly4unsupported ownership-raster holes','evidence':'Mask92opaque and continuous stone pixels independently inspected; no isolated physical void','points':context['points'],'source_context_sha256':hashlib.sha256((source/'context.json').read_bytes()).hexdigest()},indent=2)+'\n')
