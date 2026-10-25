"""Freeze complete saved-model geometry views and narrowly described contact evidence."""
from pathlib import Path
import hashlib,json,shutil
from PIL import Image,ImageDraw
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';D=B/'rock068-repair-oct25-v1';O=D/'broad-facets-v8';G=O/'geometry-gallery';G.mkdir(exist_ok=True)
for mode in ['solid','textured']:
 out=Image.new('RGB',(1600,850),'#192c49');draw=ImageDraw.Draw(out)
 for i in range(8):
  im=Image.open(O/'full-eight'/f'{mode}-v{i}.png').convert('RGBA');im.thumbnail((390,390));x=i%4*400+(400-im.width)//2;y=i//4*425+25;out.paste(im,(x,y),im);draw.text((i%4*400+8,i//4*425+8),'Original game camera' if i==0 else f'Orbit {i}',fill='white')
 out.save(G/f'{mode}-eight.png')
out=Image.new('RGB',(1600,430),'#192c49');draw=ImageDraw.Draw(out)
for i,(mode,n) in enumerate([('solid',4),('textured',4),('solid',6),('textured',6)]):
 im=Image.open(O/'lowrear-underside'/f'{mode}-v{n}.png').convert('RGBA');im.thumbnail((390,390));out.paste(im,(400*i+(400-im.width)//2,30),im);draw.text((400*i+8,8),mode+(' low rear' if n==4 else ' underside'),fill='white')
out.save(G/'supplement.png')
for source,name in [(B/'rocks-completion-oct24-v1/analysis/native-068-crop-x3.png','source.png'),(O/'native-with078.png','native-with078.png'),(D/'taper-v6/receiver-source-evidence.png','receiver.png'),(D/'context-comparison.png','historical-context.png')]:shutil.copy2(source,G/name)
body='''<h1>C3 rock068/069 — broad-facet geometry v8</h1><p>Geometry review only. Original camera is top-left in both eight-view sheets. Gray hidden faces remain unfilled; this does not approve appearance. The larger rock has broad source-supported slab planes, an observed diagonal cleft and inferred tapered rear faces. Smaller rock069 is retained.</p><h2>Original source artwork</h2><img src="source.png"><h2>Saved model: textured, eight views</h2><img src="textured-eight.png"><h2>Saved model: solid, eight views</h2><img src="solid-eight.png"><p>Ochre marks a separate source-ground-art receiver, not rock volume. Tiny rim steps and source-visible left-side scalloped depth remain; this packet does not claim those are smooth.</p><h2>Low rear and underside</h2><img src="supplement.png"><p>The rear tapers toward a narrower base. The thin painted foreground apron is a conservative artwork receiver at a 0.4 game-unit offset; it does not establish the true height of every leaf. The closed rock-body mesh has zero boundary/overshared edges and no below-ground vertices. These checks do not establish contact with an independently sampled terrain mesh.</p><h2>Receiver classification in source artwork</h2><img src="receiver.png"><h2>Original camera with exact current neighboring group078</h2><img src="native-with078.png"><p>V8 versus repaired v4 changes zero RGBA pixels with the same exact current group078. This proves original-camera preservation for those two placed groups; it is not a current full-scene/browser result.</p><h2>Earlier canonical/source comparison</h2><img src="historical-context.png"><p>Historical canonical baseline / v3 / v4 comparison; v4 and v8 exact native agreement is checked separately above. No canonical publication has occurred for this candidate.</p>'''
(G/'index.html').write_text('<!doctype html><meta charset="utf-8"><style>body{background:#192c49;color:white;font:17px sans-serif;max-width:1600px;margin:25px auto}img{max-width:100%}p{max-width:1100px;line-height:1.5}</style>'+body)
files=[*G.glob('*.png'),G/'index.html',O/'model.glb',O/'report.json',O/'native-check.json',O/'topology-contact.json',O/'standard-job.json',O/'supplement-job.json',*list((O/'full-eight').glob('*')),*list((O/'lowrear-underside').glob('*')),D/'canonical-context/root-transfer-receipt.json']
(G/'freeze.json').write_text(json.dumps({'scope':'rock068/069 geometry v8 only; appearance pending','files':{str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}},indent=2)+'\n')
print(G)
