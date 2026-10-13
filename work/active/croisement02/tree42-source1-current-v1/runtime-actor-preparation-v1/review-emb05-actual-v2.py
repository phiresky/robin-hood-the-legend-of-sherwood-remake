from pathlib import Path
import json,hashlib
import numpy as np
from PIL import Image,ImageDraw
B=Path(__file__).resolve().parent.parent;I=B/'emb05-observed-actor-gpu-proof-v2/browser-v1';C=B/'emb05-observed-actor-actual-comparison-v2/comparison.json';O=B/'emb05-observed-actor-review-v2';O.mkdir(exist_ok=False)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
r=json.loads((I/'qualification-result.json').read_text());c=json.loads(C.read_text());assert c['status']=='PASS_ALL57_ACTUAL_RGBA_MATCH_INDEPENDENT_NATIVE_POLICY_ORACLE';assert len(r['cards'])==57;assert all(x['pass']for x in r['checks']);pins={str(I/'qualification-result.json'):sha(I/'qualification-result.json'),str(C):sha(C)}
y,x=np.indices((357,368));pattern=((x//16+y//16)%2);background=np.empty((357,368,3),np.uint8);background[pattern==0]=[19,56,83];background[pattern==1]=[68,45,80];bg=Image.fromarray(background).convert('RGBA')
for card in r['cards']:
 p=I/card['path'];assert sha(p)==card['sha256'];pins[str(p)]=card['sha256']
for start in range(0,57,8):
 cards=r['cards'][start:start+8];rows=(len(cards)+3)//4;sheet=Image.new('RGB',(368*4,382*rows),(14,29,44));draw=ImageDraw.Draw(sheet)
 for i,card in enumerate(cards):
  a=Image.open(I/card['path']).convert('RGBA');composite=Image.alpha_composite(bg,a).convert('RGB');x=(i%4)*368;y=(i//4)*382;sheet.paste(composite,(x,y+25));draw.text((x+5,y+5),f"Actual tick {card['tick']} / source frame {card['phase']}",fill='white')
 sheet.save(O/f'actual-ticks-{start:02}-{start+len(cards)-1:02}.png')
html='<!doctype html><meta charset="utf-8"><title>Actual Emb05 Tree42 actor proof</title><style>body{background:#102535;color:white;font:16px sans-serif}img{max-width:100%}</style><h1>Actual Emb05 Tree42 actor proof</h1><p>57 actual saved GPU frames. Native observed positions, sprite frames, masks and creation order; current default host outline policy. Three active guards and one inactive control. Bounded Tree42 composition, not full mission rendering. Contrasting checker is presentation-only; saved capture pixels are unchanged.</p>'
for p in sorted(O.glob('*.png')):html+=f'<h2>{p.stem}</h2><img src="{p.name}">'
(O/'index.html').write_text(html);report={'status':'ALL57_ACTUAL_OUTPUT_PINS_AND_INDEPENDENT_PIXEL_CHECKS_PASS_PENDING_VISUAL_REVIEW','checks':len(r['checks']),'pins':pins,'sheets':[p.name for p in sorted(O.glob('*.png'))],'scope':r['scope'],'limits':r['limits']};(O/'report.json').write_text(json.dumps(report,indent=2)+'\n');print({'status':report['status'],'sheets':len(report['sheets']),'checks':len(r['checks'])})
