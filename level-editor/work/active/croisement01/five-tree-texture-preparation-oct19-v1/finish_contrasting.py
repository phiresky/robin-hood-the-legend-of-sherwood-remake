"""Exact coverage-based sheet assembly adapted from reviewed Tree17 producer; no synthesis."""
from pathlib import Path
import json,hashlib,shutil,sys
import numpy as np
from PIL import Image
P=Path(__file__).resolve().parent;n=int(sys.argv[1]);case_spec=json.loads((P/'approved-cases.json').read_text())[str(n)];O=P/f'tree{n:02d}'/'contrasting-inputs-v1';O.mkdir(exist_ok=False)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
S=P.parent/'tree17-gray-diagnosis-v1/synthesis-provenance-oct19-v1';transfer=json.loads((S/'transfer.json').read_text());byhash={r['sha256']:S/r['staged']for r in transfer['files']}
references=[('leicester-southeast-cottage-tree','4f965437f5399008ba8436a9ffc0e5baa52349d1864ec892d998c384337022f4'),('leicester-moat-bank-tree','7596506510505a2c24c95af1aefa7a5e74314d547e1964f35138ead500d35a0c')]
reports=[]
for scope in ['wood','crown']:
 case=P/f'tree{n:02d}'/scope;proof=json.loads((case/'derivation-proof.json').read_text());assert proof['model_sha256']==case_spec['model_sha256']
 out=O/scope;out.mkdir();sheets={k:Image.new('RGB',(2048,1024))for k in ['input','solid','object-mask','edit-mask','protected-mask','region-guide']};rows=[]
 for i in range(8):
  src={k:case/'modified/views'/f'view-{i}-{k}.png'for k in ['solid','textured','known']};a={k:np.array(Image.open(p).convert('RGBA'))for k,p in src.items()};assert all(v.shape==(512,512,4)for v in a.values());obj=a['solid'][:,:,3]>0;known=a['known'][:,:,0]>127;edit=obj&~known;protected=obj&known
  image=a['textured'][:,:,:3].copy();solid=a['solid'][:,:,:3].copy();image[~obj]=[27,64,86];solid[~obj]=[27,64,86]
  assert np.array_equal(image[obj],a['textured'][:,:,:3][obj])
  guide=np.zeros_like(image);guide[protected]=[0,80,255];guide[edit]=255
  masks={'object-mask':obj,'edit-mask':edit,'protected-mask':protected};tiles={'input':image,'solid':solid,'region-guide':guide,**{k:np.repeat((v.astype(np.uint8)*255)[:,:,None],3,axis=2)for k,v in masks.items()}}
  for k,v in tiles.items():im=Image.fromarray(v);im.save(out/f'view-{i}-{k}.png');sheets[k].paste(im,(i%4*512,i//4*512))
  rows.append({'view':i,'source_pins':{str(p):sha(p)for p in src.values()},'object_pixels':int(obj.sum()),'editable_pixels':int(edit.sum()),'protected_pixels':int(protected.sum()),'background_edit_pixels':int((edit&~obj).sum()),'object_RGB_unchanged':True})
 for k,im in sheets.items():im.save(out/f'{k}.png')
 frames=json.loads((case/'modified/views.json').read_text());frames['layout'].update(width=2048,height=1024)
 for v in frames['views']:v.update(input=f"view-{v['index']}-input.png",mask=f"view-{v['index']}-edit-mask.png",crop={'left':v['index']%4*512,'top':v['index']//4*512,'width':512,'height':512})
 (out/'views.json').write_text(json.dumps(frames,indent=2)+'\n');refs=[]
 for name,h in references:
  source=byhash[h];assert sha(source)==h;dest=out/(name+'.png');shutil.copyfile(source,dest);refs.append({'source':'material','file':str(dest),'sha256':h,'asset_id':name,'role':'Material color/detail only; do not copy shape, camera, background, gray patches or shallow proportions.'})
 refs.append({'source':'region-guide','file':str(out/'region-guide.png'),'sha256':sha(out/'region-guide.png'),'role':'WHITE editable '+scope+'; BLUE protected context; BLACK background and transparent gaps. Preserve blue and black exactly.'})
 (out/'auxiliary-references.json').write_text(json.dumps({'version':1,'input_sha256':sha(out/'input.png'),'lighting_sha256':sha(out/'solid.png'),'references':refs},indent=2)+'\n')
 reports.append({'scope':scope,'views':rows,'model_sha256':proof['model_sha256'],'frames_sha256':sha(out/'views.json'),'synthesis_ready':False,'input_approval':'pending grouped review','visual_review':'pending'})
(O/'derivation.json').write_text(json.dumps({'status':'CONTRAST_ONLY_DERIVATIVE_PENDING_REVIEW','cases':reports,'qualified_native_source_pixels':{9:2303,10:1089,12:1896,13:195,15:4594}[n],'ground_modified':False,'inference':'Crown and hidden wood color inferred. Exact packed native qualification mask protects bark. All held source pixels stay excluded.','pins':{str(p):sha(p)for p in O.rglob('*')if p.is_file()}},indent=2)+'\n')
print(O)
