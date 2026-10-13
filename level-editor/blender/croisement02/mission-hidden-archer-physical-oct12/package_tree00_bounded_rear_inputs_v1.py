"""Freeze rear-only input scope, explicit region guide and permitted references."""
from pathlib import Path
import hashlib, json, shutil
import numpy as np
from PIL import Image
from build_retained_receiver_leaf_proof import load, arr
from audit_retained_receiver_leaf_proof import image_bytes
ROOT=Path(__file__).resolve().parents[4]
BASE=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1/contact-candidate-v5'
PREP=BASE/'unknown-texture-input-v1'
WORKER=PREP/'worker';OUT=PREP/'input-review-v1';OUT.mkdir(exist_ok=False)
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
hashbytes=lambda b:hashlib.sha256(b).hexdigest()
frames=json.loads((WORKER/'modified/views.json').read_text())
assert frames['tile_size']==[512,512]
for old,new in [('textured','input'),('solid','solid')]:shutil.copyfile(WORKER/'modified'/f'{old}.png',OUT/f'{new}.png')
mask=Image.new('RGBA',(2048,1024),(255,255,255,255));objects=Image.new('L',(2048,1024));edit_sheet=Image.new('L',(2048,1024));guide=Image.new('RGB',(2048,1024),(24,66,95));rows=[]
for view in frames['views']:
 i=view['index'];v=WORKER/'modified/views';known=v/f'view-{i}-known.png';assert sha(known)==view['ownership_sha256']
 editable=np.asarray(Image.open(v/f'view-{i}-edit-mask.png'))>127
 occupied=np.asarray(Image.open(v/f'view-{i}-object-mask.png'))>127
 assert not (editable&~occupied).any()
 protected=np.asarray(Image.open(known))[:,:,0]>127
 assert np.array_equal(editable,~protected)
 pixels=np.full((512,512,4),255,np.uint8);pixels[editable,3]=0
 region=np.full((512,512,3),[24,66,95],np.uint8);region[occupied]=[45,165,90];region[editable]=[230,50,200]
 xy=((i%4)*512,(i//4)*512)
 mask.paste(Image.fromarray(pixels),xy);objects.paste(Image.fromarray(occupied.astype(np.uint8)*255),xy);edit_sheet.paste(Image.fromarray(editable.astype(np.uint8)*255),xy);guide.paste(Image.fromarray(region),xy)
 rows.append(dict(view=i,editable_pixels=int(editable.sum()),occupied_pixels=int(occupied.sum()),background_editable_pixels=0,ownership_sha256=sha(known)))
mask.save(OUT/'mask.png');objects.save(OUT/'object-mask.png');edit_sheet.save(OUT/'edit-mask.png');guide.save(OUT/'region-guide.png')
references=[]
for asset in ['leicester-southeast-cottage-tree','leicester-moat-bank-tree']:
 source=BASE.parent.parent/'permitted-reference-transfer-oct13-v1'/f'{asset}.png';target=OUT/f'{asset}.png';shutil.copyfile(source,target)
 references.append(dict(source='material',asset_id=asset,role='Leaf texture character and fine foliage grain only; do not copy shape, depth, cameras, gray patches or background.',file=str(target),sha256=sha(target)))
references.append(dict(source='region-guide',file=str(OUT/'region-guide.png'),sha256=sha(OUT/'region-guide.png'),role='MAGENTA marks editable inferred rear surface only. GREEN marks protected object/source-front regions. BLUE is background, excluded from the asset and editing. Diagnostic colors must never be copied.'))
(OUT/'auxiliary-references.json').write_text(json.dumps(dict(input_sha256=sha(OUT/'input.png'),lighting_sha256=sha(OUT/'solid.png'),references=references),indent=2)+'\n')
proof=[]
for phase in range(14):
 path=BASE/f'temporal-v1/frame-{phase:02}.glb';doc,binary=load(path);parts=[]
 for ni in [3,4,5,6]:
  p=doc['meshes'][doc['nodes'][ni]['mesh']]['primitives'][1]
  parts.append(dict(node=ni,positions=hashbytes(arr(doc,binary,p['attributes']['POSITION']).tobytes()),indices=hashbytes(arr(doc,binary,p['indices']).tobytes()),uv=hashbytes(arr(doc,binary,p['attributes']['TEXCOORD_0']).tobytes()),image=hashbytes(image_bytes(doc,binary,p['material'])),targets=[hashbytes(arr(doc,binary,t['POSITION']).tobytes())for t in p.get('targets',[])]))
 proof.append(dict(phase=phase,model_sha256=sha(path),parts=parts))
assert all([(p['positions'],p['indices'])for p in row['parts']]==[(p['positions'],p['indices'])for p in proof[0]['parts']]for row in proof)
(OUT/'all14-rear-reuse-proof.json').write_text(json.dumps(dict(status='ALL14_REAR_BASE_MESH_EQUAL_OWNER_UVS_VARY',rows=proof,limits=['Only rear positions and indices match across all14poses. Owner UVs/images vary, so every pose needs its own RGB transfer with exact original alpha and front preservation; all14GPU checks are required.']),indent=2)+'\n')
prompt='Fill only the magenta-designated unknown rear leaf and twig surfaces of the two bounded foliage clusters and their complementary receivers. Use the two attached permitted Leicester tree examples solely for painterly foliage grain and leaf material. Preserve exact known source pixels, original alpha, all silhouettes, layout, cameras and blue background. Blue is empty background, never foliage. Keep all eight views consistent and return the unchanged 2048x1024 canvas. The aligned pure gray sheet supplies lighting and shape; the region guide is an ordinary explanatory image, not an API edit mask. Local compositing independently locks all protected pixels.'
(OUT/'prompt-suffix.txt').write_text(prompt+'\n')
card=dict(id='croisement02-tree00-archer01-bounded-rear-texture-inputs',title='Crossings02 Tree00 / archer01 bounded rear texture inputs',scope='Approve these exact 2048x1024 source-preserved and solid-lighting inputs, rear-only editable regions, explicit region guide and two permitted Leicester material references. The four bounded bodies are already approved; this does not approve generated appearance, the larger four-state foliage screen or whole Tree00.',notes='Original camera is top-left. Blue background is excluded. Green guide regions are protected, magenta only is editable. Native owner fronts, independent background receiver fronts, all retained parent geometry/wood and original alpha remain protected. Rear base meshes share positions and indices across fourteen poses; owner UVs and authored pose deformation vary. Every pose will be transferred separately without changing its original alpha, fronts or animation; GPU source comparisons remain required.',images=[str(OUT/p)for p in ['input.png','solid.png','region-guide.png','object-mask.png','leicester-southeast-cottage-tree.png','leicester-moat-bank-tree.png']])
(OUT/'card.json').write_text(json.dumps(card,indent=2)+'\n')
files=list(OUT.glob('*'))+[WORKER/'model.blend',WORKER/'modified/views.json',PREP/'preparation.json',PREP/'material-slot-identity.json',BASE/'geometry-card-v1/user-approval-next36.json']
files += list((WORKER/'modified/views').glob('*.png'))
report=dict(status='AGENT_INPUT_REVIEW_PENDING_NO_API',card=card,pins={str(p):sha(p)for p in files if p.is_file()},views=rows,editable_pixels=sum(row['editable_pixels']for row in rows),background_excluded=True,original_alpha_preservation_required=True,limits=['Conservative geometry first-hit mask protects front alpha-hole neighborhoods and actual known pixels; gray rear conditioning preserves the original alpha.','Gray rear conditioning material is an input derivative, not a saved-model appearance change.','Final synthesis and bake require approved exact input scope; noAPIcalled.'])
(OUT/'manifest.json').write_text(json.dumps(report,indent=2)+'\n');print(OUT,report['editable_pixels'])
