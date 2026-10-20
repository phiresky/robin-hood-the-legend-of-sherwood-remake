"""Intersect remaining source domains with pinned masks; this never assigns RGB ownership."""
import sys,json,hashlib
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
b,t,out=map(Path,sys.argv[1:4]);indices=list(map(int,sys.argv[4].split(',')))if len(sys.argv)>4 else[96,108,109,18,120,121];assert not out.exists();out.mkdir();sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
transfer=json.loads((t/'transfer.json').read_text())
for r in transfer['files']:assert sha(Path(r['copy']))==r['sha256']
manifest=json.loads((t/'manifest.json').read_text());d=b/'bank-remaining-domain-reconciliation-v1';owner=np.array(Image.open(d/'saved-receiver-owner.png'));h,w=owner.shape;masks={}
for i in indices:
 r=manifest['masks'][i];assert r['index']==i;x,y=r['box_top_left'];a=np.array(Image.open(t/r['png']))>0;full=np.zeros((h,w),bool);full[y:y+a.shape[0],x:x+a.shape[1]]=a;masks[i]=full
rows={};panels=[]
for name in ['unresolved','manual-ambiguous']:
 visible=np.array(Image.open(d/(name+'-unassigned-visible-all-phases.png')))>0;source=np.array(Image.open(d/(name+'-unassigned-source-context.png')).convert('RGBA'));bank=visible&(owner==1);rows[name]={'bank_receiver':int(bank.sum()),'mask_intersections':{str(i):int((bank&m).sum())for i,m in masks.items()},'bank_outside_all_requested_masks':int((bank&~np.logical_or.reduce(list(masks.values()))).sum())}
 for label,selection in [('all bank receiver',bank)]+[(str(i),bank&m)for i,m in masks.items()]:
  rgba=source.copy();rgba[~selection]=0;Image.fromarray(rgba).save(out/(name+'-'+label.replace(' ','-')+'.png'))
  canvas=Image.new('RGB',(700,450),(18,32,51));crop=Image.fromarray(rgba).crop((60,120,760,540));canvas.paste(crop,(0,30),crop);ImageDraw.Draw(canvas).text((10,8),name+' / '+label+' / '+str(int(selection.sum()))+' pixels',fill='white');panels.append(canvas)
sheet=Image.new('RGB',(1400,450*((len(panels)+1)//2)),(18,32,51))
for i,p in enumerate(panels):sheet.paste(p,((i%2)*700,(i//2)*450))
sheet.save(out/'mask-intersections-sheet.png');(out/'receipt.json').write_text(json.dumps({'status':'SOURCE_MASK_INTERSECTIONS_NOT_OWNERSHIP','domains':rows,'transfer_sha256':sha(t/'transfer.json'),'domain_receipt_sha256':sha(d/'receipt.json'),'limits':['Never covered at fourteen focused ticks only; native animations1/4/7 overlap the broad domains','Mask overlap and current bank first-hit are evidence, not proof of stone material ownership','Masks120/121 are occupancy and identical; neither supplies extra RGB ownership','No geometry, source, atlas, or material changed']},indent=2)+'\n');print(json.dumps(rows,indent=2))
