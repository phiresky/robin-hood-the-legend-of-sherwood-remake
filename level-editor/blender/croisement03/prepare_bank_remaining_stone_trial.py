"""Conservative residual source candidate; no model or ownership mutation."""
import hashlib,json
from pathlib import Path
from PIL import Image,ImageDraw,ImageFilter
import numpy as np
ROOT=Path(__file__).resolve().parents[3];A=ROOT/'level-editor/work/active/croisement03';B=A/'recovery-oct12-v1';O=B/'bank-residual-exposed-stone-trial-oct20-v1';assert not O.exists();O.mkdir()
source=B/'bank-combined-source-review-v1/original.png';src=Image.open(source).convert('RGB');residual_path=B/'bank-residual-source-after-v9/domain.png';residual=np.asarray(Image.open(residual_path))>0;native_path=B/'bank-all-native-frame-coverage-v1/all-native-frame-coverage.png';native=Image.open(native_path).convert('L');guard=np.asarray(native.filter(ImageFilter.MaxFilter(7)))>0
polygons={'left_upper_cheek':[(125,270),(139,266),(139,278),(130,291),(125,290)],'left_upper_seam':[(185,265),(204,272),(206,280),(193,277),(183,271)],'left_middle_ledge':[(157,330),(177,329),(194,325),(207,323),(207,341),(197,344),(175,339),(160,336)],'left_lower_ledge':[(142,383),(163,386),(185,383),(204,378),(205,394),(197,399),(173,395),(151,390)],'right_stone_column':[(593,207),(608,207),(613,221),(608,258),(604,282),(594,311),(585,312),(588,282),(590,254)]}
wood=np.zeros_like(residual);manifest=json.loads((A/'root-wood-mask-transfer-oct20-v1/manifest.json').read_text())
for row in manifest['masks']:
 if row.get('index',row.get('id',-1)) not in range(5):continue
 path=A/'root-wood-mask-transfer-oct20-v1'/row['png']
 if path.exists():
  canvas=Image.new('L',src.size);canvas.paste(Image.open(path).convert('L'),tuple(row['box_top_left']));wood|=np.asarray(canvas)>0
selected=np.zeros_like(residual);stats=[]
for name,points in polygons.items():
 mask=Image.new('L',src.size);ImageDraw.Draw(mask).polygon(points,fill=255);domain=(np.asarray(mask)>0)&residual&~guard&~wood;selected|=domain;stats.append({'name':name,'polygon':points,'selected_pixels':int(domain.sum())})
mask=Image.fromarray((selected*255).astype('uint8'));mask.save(O/'candidate-domain.png');cut=Image.new('RGB',src.size,(18,32,51));cut.paste(src,mask=mask);cut.save(O/'candidate-source.png')
for name,box in [('left',(110,250,230,415)),('right',(565,185,630,335))]:
 panels=[src.crop(box),cut.crop(box)];sheet=Image.new('RGB',((box[2]-box[0])*8,(box[3]-box[1])*4+25),(18,32,51));ImageDraw.Draw(sheet).text((4,5),'Original camera / exact proposed source; no model changed',fill='white')
 for i,p in enumerate(panels):sheet.paste(p.resize((p.width*4,p.height*4),Image.Resampling.NEAREST),(i*p.width*4,25))
 sheet.save(O/(name+'.png'))
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();receipt={'status':'PRIVATE_SOURCE_CLASSIFICATION_TRIAL_NOT_ASSIGNED','candidate_pixels':int(selected.sum()),'residual_before':int(residual.sum()),'residual_outside_trial':int((residual&~selected).sum()),'polygons':stats,'native493_overlap':int((selected&(np.asarray(native)>0)).sum()),'wood_mask_overlap':int((selected&wood).sum()),'pins':{str(p):sha(p)for p in [source,residual_path,native_path,O/'candidate-domain.png']},'limits':['Manually selected visible rock highlights/seams, clipped to residual candidates and excluding3pixel native-alpha guard and exact wood masks0–4.','Geometry receiver/source ownership must still be checked; masks are not material labels.','Independent of pending5755 source proposal; no geometry, source atlas, or canonical mutation.']};(O/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n');print(receipt['candidate_pixels'],stats)
