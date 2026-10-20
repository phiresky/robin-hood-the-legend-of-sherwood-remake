"""Package exact proposed source pixels with full context for ownership review."""
import argparse, hashlib, json
from pathlib import Path
from PIL import Image, ImageDraw
import numpy as np
p=argparse.ArgumentParser();p.add_argument('workspace',type=Path);p.add_argument('output',type=Path);a=p.parse_args();b=a.workspace;o=a.output;assert not o.exists();o.mkdir()
r=json.loads((b/'bank-combined-stone-private-v8/receipt.json').read_text());entry=json.loads((b/'tree01-native-preview-inputs-v1/entry.json').read_text());lib=b/'tree01-native-preview-inputs-v1/library';contract=json.loads((lib/entry['contract']['path']).read_text());source=lib/contract['native']['background']['path'];assert hashlib.sha256(source.read_bytes()).hexdigest()==r['source_sha256'];src=Image.open(source).convert('RGB');selected=np.zeros((src.height,src.width),dtype=bool)
for x in r['accepted']: selected[x['xy'][1],x['xy'][0]]=True
assert int(selected.sum())==5755
mask=Image.fromarray((selected*255).astype('uint8'));mask.save(o/'applied-domain.png');cut=Image.new('RGB',src.size,(18,32,51));cut.paste(src,mask=mask);cut.save(o/'selected-source.png');src.save(o/'original.png')
coverage=np.asarray(Image.open(b/'bank-all-native-frame-coverage-v1/all-native-frame-coverage.png'))>0;assert not np.any(coverage&selected)
for name,box in [('left',(120,145,305,405)),('upper',(280,145,580,240)),('right',(480,175,640,380))]:
 original=src.crop(box);exact=cut.crop(box);over=src.copy();over.paste(Image.new('RGB',src.size,(50,130,255)),mask=Image.fromarray((coverage*160).astype('uint8')));over=over.crop(box);panels=[original,exact,over];scale=3;panel=Image.new('RGB',(original.width*scale*3,original.height*scale+28),(18,32,51))
 for i,im in enumerate(panels):panel.paste(im.resize((im.width*scale,im.height*scale),Image.Resampling.NEAREST),(i*im.width*scale,28))
 ImageDraw.Draw(panel).text((6,7),'Original artwork / exact added source / animation alpha union (493 frames)',fill='white');panel.save(o/f'{name}-3x.png')
images=['original.png','selected-source.png','left-3x.png','upper-3x.png','right-3x.png'];html='<html><meta charset="utf-8"><style>body{background:#122033;color:white;font:16px sans-serif}img{max-width:100%}figure{margin:20px 0}</style><h1>Bank exposed stone source proposal</h1><p>5,755 added source pixels on unchanged bank geometry. Only exposed stone regions selected; ambiguous green edges and native animation pixels remain excluded. Masks108/109 are mixed rock and foreground domains, not exclusive vegetation labels. Four proposed pixels have no bank receiver and remain held.</p><p>Independent saved-file verification preserves all seven meshes and previous source RGBA. Native diagnostic: 5,746/5,755 added samples within1RGB; nine edge deviations, maximum18. Material ownership still requires review. No generated fill or canonical integration.</p>'
for name in images:html+=f'<figure><figcaption>{name}</figcaption><img src="{name}"></figure>'
(o/'index.html').write_text(html+'</html>');(o/'scope.json').write_text(json.dumps({'status':'SOURCE_SCOPE_REQUIRES_REVIEW','new_source_pixels':5755,'held':r['held'],'model':str((b/'bank-combined-stone-private-v9/worker.blend').resolve()),'source_domain_sha256':hashlib.sha256((o/'applied-domain.png').read_bytes()).hexdigest(),'geometry_changed':False,'ownership_not_established_by_raster_agreement':True},indent=2)+'\n')
