"""Package saved renders with contrasting backgrounds and explicit foreground masks."""
from pathlib import Path
import hashlib, json
from PIL import Image, ImageDraw
ROOT=Path(__file__).resolve().parents[4]
BASE=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1/contact-candidate-v5/saved-review-eight-v1'
manifest=json.loads((BASE/'manifest.json').read_text())
assert len(manifest['rows'])==48
OUT=BASE/'contrast-review';OUT.mkdir(exist_ok=False)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
rows=[]
for row in manifest['rows']:
 path=Path(row['path']);assert sha(path)==row['sha256']
 rgba=Image.open(path).convert('RGBA');mask=rgba.getchannel('A')
 background=Image.new('RGBA',rgba.size,(24,66,95,255));background.alpha_composite(rgba)
 target=OUT/path.name;background.convert('RGB').save(target)
 mask_path=OUT/(path.stem+'-object-mask.png');mask.save(mask_path)
 rows.append(dict(**row,contrast_path=str(target),contrast_sha256=sha(target),object_mask=str(mask_path),object_mask_sha256=sha(mask_path),mask_scope='Whole new closed geometry silhouette'if row['mode']=='solid'else 'Alpha-visible foreground; background excluded; context includes retained parent'))
for phase in [0,7]:
 for mode in ['textured','solid','context']:
  sheet=Image.new('RGB',(1280,700),(24,66,95));draw=ImageDraw.Draw(sheet)
  for index,angle in enumerate(range(0,360,45)):
   path=OUT/f'phase{phase:02}-{mode}-{angle}.png';image=Image.open(path).resize((320,320),Image.Resampling.LANCZOS)
   x=(index%4)*320;y=(index//4)*350;sheet.paste(image,(x,y+25));draw.text((x+4,y+5),f'{mode} phase{phase:02} / '+('original camera'if angle==0 else f'{angle} degrees'),fill='white')
  sheet.save(OUT/f'phase{phase:02}-{mode}-eight.jpg',quality=94)
report=dict(status='SAVED48_REVIEW_PENDING',input_manifest_sha256=sha(BASE/'manifest.json'),background_rgb=[24,66,95],rows=rows,limits=['No source/model/texture changed: only saved-render compositing.','Explicit object masks exclude background; solid masks describe full new physical envelopes, textured masks retain observed alpha holes.','No texture-synthesis edit mask prepared or approved here. Future synthesis must explicitly separate editable hidden surface from known source and background.','Gray material represents unapproved inferred rear appearance.','Original camera is always first, top left.'])
(OUT/'manifest.json').write_text(json.dumps(report,indent=2)+'\n')
print(OUT)
