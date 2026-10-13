"""Attribute the bounded sprig window against independently saved native layers."""
from pathlib import Path
import hashlib, json
import numpy as np
from PIL import Image
ROOT=Path(__file__).resolve().parents[4]
BASE=ROOT/'level-editor/work/active/croisement02'
OUT=BASE/'connected-sprig-candidate-v4/native-background-attribution-v1'
OUT.mkdir(exist_ok=True)
contract=BASE/'shrub80-contact-evidence-transfer-oct13-v1/canonical-archer04/archer04-Tac19_FoB_EC.json'
native=json.loads(contract.read_text())['native']
window=(490,9,526,40)
pins={str(contract.relative_to(ROOT)):hashlib.sha256(contract.read_bytes()).hexdigest()}
def image(ref):
    p=ROOT/'level-editor/library'/ref['path']; raw=p.read_bytes(); sha=hashlib.sha256(raw).hexdigest()
    assert sha==ref['sha256'],p
    pins[str(p.relative_to(ROOT))]=sha
    im=Image.open(p).convert('RGBA');assert im.size==(ref['width'],ref['height'])
    return im
bg=image(native['background'])
intersections=[]
for kind,entries in [('element',native['elements']),('background_state',native['background_states']),('patch_state',native['patch_states'])]:
    for entry in entries:
        framegroups={'frames':entry['frames']} if 'frames' in entry else {k:entry[k] for k in ['initial','transition','final'] if k in entry}
        for group,frames in framegroups.items():
            for i,f in enumerate(frames):
                x,y=[a+b for a,b in zip(entry['display_position'],f['offset'])]
                if x<window[2] and y<window[3] and x+f['width']>window[0] and y+f['height']>window[1]:
                    intersections.append(dict(kind=kind,id=entry['id'],group=group,frame=i,position=[x,y],reference=f))
assert len(intersections)==14 and all(r['id']=='animation5' and r['kind']=='element' for r in intersections),intersections
points=[(503,17),(506,24),(507,25),(513,25),(506,26),(508,26)]
rows=[]
for row in intersections:
    im=image(row['reference']);x,y=row['position']; arr=np.asarray(im.crop((window[0]-x,window[1]-y,window[2]-x,window[3]-y)))
    owner=arr[:,:,3]>0
    Image.fromarray(np.where(owner,1,0).astype(np.uint8)).save(OUT/f"frame-{row['frame']:02}-contributor.png")
    composite=bg.crop(window);composite.alpha_composite(Image.fromarray(arr));composite.save(OUT/f"frame-{row['frame']:02}-native-composite.png")
    values=[]
    for pt in points:
        rgba=im.getpixel((pt[0]-x,pt[1]-y));assert rgba[3]==0
        values.append(dict(map_pixel=list(pt),owner_rgba=list(rgba),background_rgba=list(bg.getpixel(pt)),contributor='background'))
    rows.append(dict(frame=row['frame'],owner_pixels=int(owner.sum()),background_pixels=int((~owner).sum()),persistent_receiver_pixels=values))
report=dict(status='INDEPENDENT_NATIVE_LAYER_ATTRIBUTION_PROVEN',mission=native['mission'],window=list(window),label_values={'0':'background','1':'animation5'},examined_elements=len(native['elements']),examined_patch_states=len(native['patch_states']),examined_background_states=len(native['background_states']),intersecting_sources=intersections,rows=rows,pins=pins,limits=['Native background is independently identified; semantic physical identity or depth of a static foliage body is not established by layer attribution.','All states and element frame bounds were examined. Only animation5 intersects this window, so no ordering assumption between competing sprites is needed.','This does not waive missing owner pixels or establish a finished physical receiver.','The old untouched mesh is a comparison input, not authoritative geometry or source ownership.'])
(OUT/'report.json').write_text(json.dumps(report,indent=2)+'\n')
print(report['status'],len(pins),'pinned inputs;',len(rows),'poses')
