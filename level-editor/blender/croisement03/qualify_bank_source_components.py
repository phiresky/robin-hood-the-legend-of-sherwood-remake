"""Build source-context cards for contiguous bank proposals, never assign materials."""
import argparse,json,hashlib
from pathlib import Path
import numpy as np
from scipy.ndimage import binary_dilation,label,find_objects
from PIL import Image,ImageDraw
p=argparse.ArgumentParser();p.add_argument('workspace',type=Path);p.add_argument('output',type=Path);p.add_argument('--domain',type=Path);a=p.parse_args();b=a.workspace;o=a.output;assert not o.exists();o.mkdir()
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();mask_path=a.domain or b/'bank-exposed-upper-stone-proposal-v1/proposed-source-domain.png';coverage_path=b/'bank-all-native-frame-coverage-v1/all-native-frame-coverage.png';s=np.asarray(Image.open(mask_path))>0;c=np.asarray(Image.open(coverage_path))>0
entry=json.loads((b/'tree01-native-preview-inputs-v1/entry.json').read_text());lib=b/'tree01-native-preview-inputs-v1/library';contract=json.loads((lib/entry['contract']['path']).read_text());source=lib/contract['native']['background']['path'];assert sha(source)==contract['native']['background']['sha256'];src=Image.open(source).convert('RGB');lab,n=label(s&~binary_dilation(c,iterations=3));rows=[]
for i,sl in enumerate(find_objects(lab),1):
 count=int((lab[sl]==i).sum())
 if count<20:continue
 box=[sl[1].start,sl[0].start,sl[1].stop,sl[0].stop];crop=[max(0,box[0]-12),max(0,box[1]-12),box[2]+12,box[3]+12];local=src.crop(crop);selected=Image.fromarray(((lab==i)*255).astype('uint8'));cut=Image.new('RGB',src.size,(18,32,51));cut.paste(src,mask=selected);cut=cut.crop(crop);panel=Image.new('RGB',(local.width*8,local.height*4+25),(18,32,51));panel.paste(local.resize((local.width*4,local.height*4),Image.Resampling.NEAREST),(0,25));panel.paste(cut.resize((cut.width*4,cut.height*4),Image.Resampling.NEAREST),(local.width*4,25));ImageDraw.Draw(panel).text((5,5),f'Component {i}; {count} pixels; {box}; original / selected',fill='white');panel.save(o/f'component-{i}.png');selected.save(o/f'mask-{i}.png');rows.append({'id':i,'pixels':count,'box':box,'image':f'component-{i}.png','mask':f'mask-{i}.png','classification':'PENDING_VISUAL_REVIEW'})
np.save(o/'components.npy',lab);r={'status':'CONSERVATIVE_COMPONENTS_REQUIRE_SOURCE_REVIEW','inputs':{str(p.resolve()):sha(p)for p in [mask_path,coverage_path,source]},'native_guard_pixels':3,'minimum_component_pixels':20,'components':rows,'limits':['Connected source gaps and distance to native foliage do not establish material identity.','No material assignment or geometry change.']};(o/'receipt.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(rows))
