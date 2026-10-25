"""Assemble original-camera-first saved-model geometry evidence on a contrasting background."""
from pathlib import Path
import json,hashlib,html
from PIL import Image,ImageDraw
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';H=B/'rocks-completion-oct24-v1';D=B/'rock068-repair-oct25-v1';G=D/'gallery';G.mkdir(exist_ok=True)
for mode in ['textured','solid']:
 out=Image.new('RGB',(1600,850),(28,42,75));draw=ImageDraw.Draw(out)
 for i in range(8):
  im=Image.open(D/f'views-v4/{mode}-v{i}.png').convert('RGBA');im.thumbnail((390,390));x=i%4*400+(400-im.width)//2;y=i//4*425+25;out.paste(im,(x,y),im);draw.text((i%4*400+8,i//4*425+8),'Original game camera' if i==0 else f'Orbit {i} (45-degree steps)',fill='white')
 out.save(G/f'{mode}-eight.png')
source=H/'analysis/native-068-crop-x3.png';Image.open(source).save(G/'source-crop.png');Image.open(H/'candidates/group-068-v3/gamecam.png').save(G/'historical-v3-context.png')
Image.open(D/'context-comparison.png').save(G/'context-current.png')
body='''<h1>C3 rock068 / rock069 — geometry v4</h1><p>Source-facing rock shapes and ground apron; hidden surfaces remain gray pending texture work. Original camera is top-left in both eight-view sheets.</p><p>The v3 duplicate ground triangle is separated from the closed rock body. Its exact source-facing triangle remains; the coincident hidden duplicate is removed. Body checks: zero boundary edges, zero overshared edges, zero directed duplicates. This is a candidate geometry review, not publication or whole-map completion.</p><h2>Source artwork</h2><img src="source-crop.png"><h2>Saved candidate: textured</h2><img src="textured-eight.png"><h2>Saved candidate: solid</h2><img src="solid-eight.png"><h2>Current placed group078 context</h2><p>Canonical baseline, v3 and v4 with the exact current neighboring group078. V3 versus v4 changes zero RGBA pixels. Transparent ground: two models only.</p><img src="context-current.png"><h2>Historical full-scene v3 source comparison</h2><p>Native / installed baseline / v3 / differences. V4 is separately checked against v3 in the original camera. This historical image is not a current whole canonical-scene pass.</p><img src="historical-v3-context.png">'''
(G/'index.html').write_text('<!doctype html><meta charset="utf-8"><style>body{background:#16243b;color:#eee;font:17px sans-serif;max-width:1600px;margin:25px auto}img{max-width:100%}p{max-width:1000px}</style>'+body)
files=[*G.glob('*'),D/'candidate-v4/model.glb',D/'candidate-v4/repair.json',D/'native-parity.json',D/'context-check.json',D/'scope.json'];(G/'freeze.json').write_text(json.dumps({'scope':'rock068/069 geometry candidate only','files':{str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}},indent=2)+'\n');print(G)
