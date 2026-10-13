from pathlib import Path
import hashlib,json,numpy as np
from PIL import Image
I=Path(__file__).resolve().parent;P=I/'eight-mission-browser-v15';B=P/'browser-v1';O=I/'eight-mission-independent-review-v15';O.mkdir(exist_ok=False)
read=lambda p:json.loads(p.read_text());sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
events=read(P/'admission.json');assert events[-1]['event']=='terminal' and events[-1]['detail']['exit_code']==0
terminal=read(B/'terminal.json');assert terminal['server_closed'] is True and terminal['browser_exit'] in [None,0]
assert not (B/'failure.json').exists()
r=read(B/'result.json');assert r['status']=='TREE42_EIGHT_MISSION_VIEWPORT_CHECKED_PENDING_ROOT_REVIEW';assert r['checks'] and all(c['pass'] is True for c in r['checks'])
missions=[m['mission'] for m in read(P/'config.json')['missions']];assert len(missions)==8;assert len(r['samples'])==456
assert {(s['mission'],s['tick'],s['phase']) for s in r['samples']}=={(m,t,(t%56)//4) for m in missions for t in range(57)}
images=[]
for m in missions:
 paths=[B/f'tree42-{m}-original-{t}.png' for t in [0,28,56]];arrays=[np.array(Image.open(p).convert('RGBA')) for p in paths]
 assert np.array_equal(arrays[0],arrays[2]),m+' cycle closure differs'
 diff=np.any(arrays[0]!=arrays[1],axis=2);ys,xs=np.where(diff);assert len(xs)>0,m+' missing visible motion'
 images.append({'mission':m,'tick28_changed_pixels':len(xs),'change_bounds':[int(xs.min()),int(ys.min()),int(xs.max()+1),int(ys.max()+1)],'tick56_exact_tick0':True,'image_pins':{str(p):sha(p) for p in paths}})
report={'status':'PASS_EIGHT_MISSION_NUMERIC_AND_CAPTURE_CLOSURE','scope':'Frozen actual editor run; root visual review and publication remain separate gates.','checks':len(r['checks']),'samples':456,'missions':images,'pins':{str(p):sha(p) for p in [P/'admission.json',P/'packet-pins.json',B/'terminal.json',B/'result.json',B/'consumed-pins.json',B/'module-pins.json',B/'dependency-preflight.json']}}
(O/'receipt.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({'status':report['status'],'checks':report['checks'],'samples':456,'per_mission':[(x['mission'],x['tick28_changed_pixels'],x['change_bounds']) for x in images]}))
