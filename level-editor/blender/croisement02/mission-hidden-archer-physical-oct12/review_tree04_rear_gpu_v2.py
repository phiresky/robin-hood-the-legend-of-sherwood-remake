"""Independently compare every captured source pixel and build all-capture sheets."""
from pathlib import Path
import hashlib,json
import numpy as np
from PIL import Image,ImageDraw
ROOT=Path(__file__).resolve().parents[4];BASE=ROOT/'level-editor/work/active/croisement02/connected-sprig-candidate-v12/rear-texture-transfer-v2/root-gpu-v2';CAP=BASE/'captures';OUT=BASE/'contact-review-v1';OUT.mkdir(exist_ok=False)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def read(path):return np.asarray(Image.open(path).convert('RGBA')).copy()
config=json.loads((BASE/'config.json').read_text());runtime=json.loads((CAP/'runtime.json').read_text());assert len(runtime['results'])==14
background=read(Path(config['background']['path']));assert sha(Path(config['background']['path']))==config['background']['sha256'];rows=[];panels=[];pins={}
for frame in config['frames']:
 i=frame['frame'];original=read(Path(frame['native']['path']));scope=read(Path(frame['scope']['path']));assert sha(Path(frame['native']['path']))==frame['native']['sha256'];assert sha(Path(frame['scope']['path']))==frame['scope']['sha256'];mask=scope[:,:,3]>0;owned=original[:,:,3]>0;expected=np.where(owned[:,:,None],original,background)
 captures={kind:read(CAP/f'phase-{i}-{kind}.png')for kind in ['full','isolated-owner','extracted-owner']};assert all(a.shape==(31,36,4)for a in [original,scope,background,*captures.values()]);ex=captures['extracted-owner'];full=captures['full'];isolated=captures['isolated-owner'];differences=dict(ownerAlpha=int(np.count_nonzero(mask&((ex[:,:,3]>0)!=owned))),ownerColor=int(np.count_nonzero(mask&owned&np.any(ex!=original,2))),fullColor=int(np.count_nonzero(mask&np.any(full!=expected,2))),isolatedExtra=int(np.count_nonzero(mask&~owned&(isolated[:,:,3]>0))))
 assert differences==runtime['results'][i]['differences'];assert not any(differences[k]for k in ['ownerAlpha','ownerColor','fullColor'])
 rows.append(dict(frame=i,scope_pixels=int(mask.sum()),owner_pixels=int((mask&owned).sum()),differences=differences,source_sha256=frame['native']['sha256'],scope_sha256=frame['scope']['sha256']))
 scope_view=np.zeros_like(scope);scope_view[mask]=[235,235,235,255]
 panels.append([expected,full,original,ex,isolated,scope_view])
 for kind in captures:p=CAP/f'phase-{i}-{kind}.png';pins[str(p)]=sha(p)
headers=['Native full reference','Actual GPU full','Native owner reference','Actual GPU extracted','Actual GPU owner alone','Fixed source scope']
for part in range(2):
 sheet=Image.new('RGB',(1464,1600),(24,66,95));draw=ImageDraw.Draw(sheet);draw.text((12,8),'Tree04 rear fill: actual GPU captures. Compare only inside the fixed source scope. Original camera throughout.',fill='white')
 for column,label in enumerate(headers):draw.text((12+column*244,30),label,fill='white')
 for row in range(7):
  i=part*7+row;y=58+row*219;draw.text((12,y),f'Pose {i:02} / exact source RGBA',fill='white')
  for column,pixels in enumerate(panels[i]):
   im=Image.fromarray(pixels).resize((216,186),Image.Resampling.NEAREST);bg=Image.new('RGBA',im.size,(24,66,95,255));bg.alpha_composite(im);sheet.paste(bg.convert('RGB'),(12+column*244,y+18))
 path=OUT/f'poses-{part*7:02}-{part*7+6:02}.png';sheet.save(path);pins[str(path)]=sha(path)
witness=Image.new('RGB',(780,270),(24,66,95));draw=ImageDraw.Draw(witness);wrows=[]
for i,(name,alpha)in enumerate([('opaque-front',0),('alpha-hole',255),('opaque-behind',255)]):
 p=CAP/f'witness-{name}.png';a=read(p);assert a.shape==(1,1,4)and a[0,0,3]==alpha;im=Image.fromarray(a).resize((160,160),Image.Resampling.NEAREST);bg=Image.new('RGBA',im.size,(24,66,95,255));bg.alpha_composite(im);witness.paste(bg.convert('RGB'),(24+i*260,65));draw.text((24+i*260,16),name,fill='white');draw.text((24+i*260,35),f'Actual alpha {alpha}',fill='white');pins[str(p)]=sha(p);wrows.append(dict(name=name,actual=a[0,0].tolist()))
witness.save(OUT/'depth-witnesses.png');pins[str(OUT/'depth-witnesses.png')]=sha(OUT/'depth-witnesses.png');assert len(list(CAP.glob('*.png')))==45
(OUT/'independent-review.json').write_text(json.dumps(dict(status='PASS_ALL14_EXACT_FIXED_SOURCE_RGBA_PENDING_ROOT_VISUAL_REVIEW',actual_captures=45,rows=rows,depth_witnesses=wrows,pins=pins,limits=['Nearest diagnostic sampling; broader production integration remains separate.','Owner-alone extras are diagnostic and absent with the retained receiver depth.','All three contact sheets require root visual review; texture appearance approval is still pending.']),indent=2)+'\n');print('All14 independent source comparisons exact;45actual captures on3sheets')
