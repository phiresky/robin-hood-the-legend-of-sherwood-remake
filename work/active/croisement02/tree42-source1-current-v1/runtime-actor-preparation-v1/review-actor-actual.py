from pathlib import Path
import hashlib,json
from PIL import Image,ImageDraw
B=Path(__file__).resolve().parent.parent;I=B/'runtime-actor-gpu-proof-v1/browser-v1';O=B/'runtime-actor-actual-review-v1';O.mkdir(exist_ok=False);r=json.loads((I/'qualification-result.json').read_text());assert r['status']=='ACTOR_GPU_DIAGNOSTIC_PASS_PENDING_ROOT_REVIEW';assert len(r['cards'])==84 and len(r['checks'])==374 and all(c['pass']for c in r['checks']);pins={}
def pin(p):pins[str(p)]=hashlib.sha256(p.read_bytes()).hexdigest()
pin(I/'qualification-result.json');pin(I/'production-module-loads.json');pin(I/'process-final.json')
for c in r['cards']:
 p=I/c['path'];pin(p);assert pins[str(p)]==c['sha256']
for start in [0,4,8,12]:
 count=min(4,14-start);sheet=Image.new('RGB',(368*6,382*count),(35,35,35));d=ImageDraw.Draw(sheet)
 for c in r['cards']:
  if start<=c['phase']<start+count:
   col=int(c['path'][5:8])%6;x=col*368;y=(c['phase']-start)*382;d.text((x+4,y+4),f"{c['phase']}: {c['probe']}",fill='white');im=Image.open(I/c['path']);sheet.paste(im,(x,y+25))
 sheet.save(O/f'full-phases-{start:02}.png')
for start in [0,7]:
 sheet=Image.new('RGB',(6*128,7*122),(35,35,35));d=ImageDraw.Draw(sheet)
 for c in r['cards']:
  if start<=c['phase']<start+7:
   col=int(c['path'][5:8])%6;x=col*128;y=(c['phase']-start)*122;d.text((x+2,y+2),f"{c['phase']} {c['probe']}",fill='white');crop=Image.open(I/c['path']).crop((142,151,190,235)).convert('RGB');sheet.paste(crop.resize((48,84)),(x+30,y+25))
 sheet.save(O/f'actor-contact-phases-{start:02}.png')
report={'status':'ALL84_ACTUAL_OUTPUT_PINS_AND374_CHECKS_PASS_PENDING_VISUAL_REVIEW','pins':pins,'scope':r['scope'],'limits':r['limits'],'sheets':sorted(p.name for p in O.glob('*.png'))};(O/'report.json').write_text(json.dumps(report,indent=2)+'\n');print({'status':report['status'],'pins':len(pins),'sheets':len(report['sheets'])})
