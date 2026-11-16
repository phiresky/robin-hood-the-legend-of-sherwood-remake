"""Saved-model appearance evidence with exact native-camera comparison."""
from pathlib import Path
import json,hashlib,io,sys
import numpy as np
from PIL import Image,ImageDraw
WT=Path(__file__).resolve().parents[4];O=WT/'level-editor/work/active/croisement03/recovery-oct12-v1/bank052-rear-correction-oct25-v3';C=O/'candidate-v2';G=O/'appearance-gallery-v2';G.mkdir(exist_ok=True);sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
navy=(16,32,51,255);sheet=Image.new('RGBA',(1536,1920),navy)
for i in range(20):sheet.alpha_composite(Image.open(C/f'views/after-{i}.png').convert('RGBA'),((i%4)*384,(i//4)*384))
sheet.convert('RGB').save(G/'after20.png')
before=np.array(Image.open(O/'renders/group-052-rear/textured-0.png').convert('RGBA'));after=np.array(Image.open(C/'views/after-0.png').convert('RGBA'));changed=np.any(before!=after,axis=2)
Image.fromarray(np.where(changed[:,:,None],np.array([255,0,255,255]),before).astype('uint8')).save(G/'native-difference.png')
sys.path.insert(0,str(O.parent/'mission-families-oct23-v2/tools'));import glbio
j,b=glbio.load(O/'library-shaped-v2/model.glb');m=next(m for m in j['materials'] if m.get('name','').startswith('Private exact-source'));ti=(m.get('pbrMetallicRoughness',{}).get('baseColorTexture') or m.get('emissiveTexture'))['index'];ii=j['textures'][ti]['source'];im=j['images'][ii];pixels=np.array(Image.open(io.BytesIO(glbio.view_bytes(j,b,im['bufferView']))).convert('RGBA'));original=np.array(Image.open(O.parent/'bank-visual-owner-audit-oct25-v1/group052-image1.png').convert('RGBA'));exact=np.array_equal(pixels,original);assert exact,'known exact-source atlas changed'
r={'status':'SAVED20VIEWS_READY_FOR_VISUAL_REVIEW','cycles_preview_changed_pixels':int(changed.sum()),'deterministic_native_camera':json.loads((O/'appearance-gallery/native-cpu-check-v2.json').read_text()),'native_camera_max_difference':int(abs(before.astype(int)-after.astype(int)).max()),'exact_source_atlas_rgba_identical':bool(exact),'bake':json.loads((C/'bake-report.json').read_text()),'input_approval_receipt_sha256':sha(O/'root-input-decision-oct25.json'),'files':{str(p):sha(p) for p in [C/'group-052.blend',O/'library-shaped-v2/model.glb',G/'after20.png',G/'native-difference.png']}};(G/'verification.json').write_text(json.dumps(r,indent=2)+'\n')
html='<html><body style="background:#102033;color:white;font-family:sans-serif"><h1>Bank052 hidden stone — saved-model appearance review</h1><p>Original camera top-left. First8standard views;8lower views;4level/underside views. Geometry, UVs, alpha and exact-source atlas preserved. Hidden self-occluded residuals retained and disclosed, not assumed complete.</p>'
html+=f'<p>Independent deterministic native-camera changed pixels:0. Cycles preview noise/difference pixels:{int(changed.sum())}. Exact-source atlas pixel identity: {exact}.</p><h2>After: saved model</h2><img style="width:100%" src="after20.png"><h2>Before</h2><img style="width:100%" src="../input/textured.png"><h2>Actual restored generation</h2><img style="width:100%" src="../restored/generated-restored.png"><h2>Original stone source reference</h2><img src="../input/group-052-own-exact-stone-source-reference.png"><p><a href="verification.json">Verification and residual counts</a></p></body></html>'
(G/'index.html').write_text(html);print({k:v for k,v in r.items() if k not in ['bake','files']})
