"""Read saved screenshots only; build scoped contact sheets without touching the live packet."""
from pathlib import Path
import json,hashlib,sys,html,numpy as np
from PIL import Image,ImageDraw
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';P=B/'archer-terminal-browser-oct25-v1';A=P/'browser-result/artifacts';G=B/'archer-terminal-final-review-oct26-v1';G.mkdir(exist_ok=True);stage=B/'mission-families-oct23-v2/archer02-publication-v1/stage/library';sys.path.insert(0,str(B/'mission-families-oct23-v2/tools'));import glbio
load=lambda p:json.loads(p.read_text());sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();cfg=load(P/'archer/config.json');rect=load(B/'archer-mounds-browser-oct25-v5/browser-result/artifacts/archer-interaction-proof.json')['evidence']['canvas']['rect'];proof=load(A/'proof.json');assert proof['failed']==0 and proof['checks']==145;states=['initial','transition-0','transition-1','transition-2','terminal-tick5-absent','applied-absent'];tags=['game','orbit90','orbit180','orbit270'];elev=np.deg2rad(35);mapping=[];sections=[]
def vertices(model):
 p=stage/model['model'];assert sha(p)==model['model_sha256'];d,b=glbio.load(p);return np.concatenate([t.reshape(-1,3) for _,_,_,t in glbio.triangles(d,b)])+np.array(model['position'])
def sheet(name,cells,columns):
 width,height=460,330;out=Image.new('RGB',(columns*width,((len(cells)+columns-1)//columns)*height),'#173c4b');draw=ImageDraw.Draw(out)
 for i,(f,box) in enumerate(cells):
  x=(i%columns)*width;y=(i//columns)*height;draw.text((x+10,y+8),f.name,fill='white')
  assert f.exists(),f
  if f.exists():
   im=Image.open(f);assert im.size==(1440,757),im.size;assert box[0]>=rect['x'] and box[2]<=rect['x']+rect['width'];assert box[1]>=rect['y'] and box[3]<=min(im.height,rect['y']+rect['height']);im=im.crop(box).convert('RGB');im.thumbnail((width-20,height-45));out.paste(im,(x+(width-im.width)//2,y+35+(height-45-im.height)//2));mapping.append({'filename':f.name,'source':str(f),'sha256':sha(f),'screenshot_size':[1440,757],'viewport':rect,'crop':box})
  else:draw.text((x+15,y+70),'CAPTURE NOT YET SAVED',fill='#ffd080')
 out.save(G/name)
for row in cfg['rows']:
 initial=vertices(row['initial']);allv=np.concatenate([initial,*[vertices(x) for x in row['motion_frames']]]);center=(initial.min(0)+initial.max(0))/2;span=float(np.ptp(initial,axis=0).max());scale=rect['height']/(2*max(span*1.6,60));boxes={}
 for tag,angle in zip(tags,[0,90,180,270]):
  a=np.deg2rad(angle);right=np.array([np.cos(a),0,-np.sin(a)]);up=np.array([-np.sin(a)*np.sin(elev),np.cos(elev),-np.cos(a)*np.sin(elev)]);q=allv-center;xy=np.c_[rect['x']+rect['width']/2+q@right*scale,rect['y']+rect['height']/2-q@up*scale];boxes[tag]=[max(int(rect['x']),int(np.floor(xy[:,0].min()-18))),max(int(rect['y']),int(np.floor(xy[:,1].min()-18))),min(int(rect['x']+rect['width']),int(np.ceil(xy[:,0].max()+18))),min(int(rect['y']+rect['height']),int(np.ceil(xy[:,1].max()+18)))]
 name=row['slug']+'-game-six.png';sheet(name,[(A/f'archer-{row["slug"]}-{s}-game.png',boxes['game']) for s in states],3);names=[name]
 for state in states:
  name=row['slug']+'-'+state+'-four.png';sheet(name,[(A/f'archer-{row["slug"]}-{state}-{tag}.png',boxes[tag]) for tag in tags],2);names.append(name)
 sections.append('<h2>'+row['mission']+'</h2>'+''.join('<p><a href="'+n+'"><img src="'+n+'"></a></p>' for n in names))
(G/'index.html').write_text('<!doctype html><meta charset="utf-8"><style>body{background:#173c4b;color:white;font:17px sans-serif;margin:30px}img{max-width:100%}a{color:#bef}</style><h1>Archer02 saved captures — final visual review pending</h1><p>The browser finished with 145 checks passed, zero failed, and 120 captures. Visual acceptance remains pending; this is not whole-map approval. Original camera first. Every tile identifies its exact screenshot filename; missing captures are explicit. Crops use the union of the four model bounds under the fixed initial framing. Absence uses the identical crop. Neighboring scenery is outside this scope.</p><p>Actual saved screenshots are 1440×757, despite the requested 1440×900 browser window. The visible canvas bounds are x284,y53,width852,height672, matching the prior actual fixture measurement; all crops are clipped to that viewport. Full screenshots are untouched.</p>'+''.join(sections))
(G/'mapping.json').write_text(json.dumps({'status':'FUNCTIONAL_PASS_VISUAL_REVIEW_PENDING_MAP_INCOMPLETE','source_count':len(set(x['source'] for x in mapping)),'rows':mapping},indent=2)+'\n');assert len(set(x['source'] for x in mapping))==120
print(json.dumps({'gallery':str(G),'saved_sources':len(set(x['source'] for x in mapping))}))
