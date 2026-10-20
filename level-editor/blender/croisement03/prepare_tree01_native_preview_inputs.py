"""Freeze native animation inputs for a private ordered preview; never alter source assets."""
import argparse,json,hashlib,shutil
from pathlib import Path
import numpy as np
from PIL import Image
p=argparse.ArgumentParser();p.add_argument('data',type=Path);p.add_argument('background',type=Path);p.add_argument('output',type=Path);a=p.parse_args();a.output.mkdir(exist_ok=False);library=a.output/'library';library.mkdir();resources=[]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def pin(p):return {'path':str(p.resolve()),'sha256':sha(p)}
def copy(p,kind):
 digest=sha(p);dest=library/'c3-native-private/resources'/f'{digest}.{kind}';dest.parent.mkdir(parents=True,exist_ok=True)
 if not dest.exists():shutil.copyfile(p,dest)
 r={'path':str(dest.relative_to(library)),'sha256':digest}
 if kind=='png':r.update(zip(('width','height'),Image.open(dest).size))
 return r
levels=a.data/'Data/Levels';levelpath=levels/'Croisement03.rhp.json';missionpath=levels/'Emb03_FoC_MP.rhm.json';level=json.loads(levelpath.read_text());mission=json.loads(missionpath.read_text());assert mission['header']['map_filename']=='Croisement03';animations=[]
for i,row in enumerate(level['animations']):
 sprite=row['sprite'];bank=a.data/'Data/Animations/Day'/f"{sprite['frame_profile_name']}.rhs.d";manifest=bank/'manifest.json';meta=json.loads(manifest.read_text());profile=next(p for p in meta['profiles']if p['name']==sprite['profile_name']);assert len(profile['rows'])==1;frames=[]
 for j,frame in enumerate(profile['rows'][0]['frames']):
  raw=bank/profile['name']/profile['rows'][0]['path']/frame['file'];rgba=np.array(Image.open(raw).convert('RGBA'));rgb=rgba[:,:,:3].astype(np.uint16);packed=((rgb[:,:,0]>>3)<<11)|((rgb[:,:,1]>>2)<<5)|(rgb[:,:,2]>>3);transparent=packed==0x07c0;shadow=(packed==0x001f)&(rgba[:,:,3]>0);assert not shadow.any(),('Shadow encoding requires source-specific retained destination-key proof',i,j);rgba[transparent]=0
  tmp=a.output/'normalized.png';Image.fromarray(rgba).save(tmp);f=copy(tmp,'png');tmp.unlink();f.update(offset=[int(frame['offset_x']),int(frame['offset_y'])],delay=frame['delay']);frames.append(f);resources.append({'animation':i,'frame':j,'raw':pin(raw),'normalized':f,'key_pixels':int(transparent.sum()),'shadow_pixels':0})
 animations.append({'index':i,'center':[profile['center_x'],profile['center_y']],'frames':frames,'manifest':pin(manifest),'pixel_format':meta['pixel_format']})
map_inventory=[]
for path in sorted(levels.glob('*.rhp.json')):
 d=json.loads(path.read_text());rows=d.get('animations',[]);map_inventory.append({'map':path.stem.removesuffix('.rhp'),'animations':len(rows),'display_polylines':sum(bool(r['display_polyline'])for r in rows),'elevated':sum(r['sprite']['elevation']>0 for r in rows),'source':pin(path)})
receipt={'status':'INPUTS_PREPARED_NOT_A_RUNTIME_PASS','level':copy(levelpath,'json'),'mission':copy(missionpath,'json'),'background':copy(a.background,'png'),'mission_name':'Emb03_FoC_MP','animations':animations,'frame_conversion':resources,'affected_map_inventory':map_inventory,'limits':['All15native animations retained as complete shared owners.','No physical geometry, source pixels, masks, native elevation or gameplay anchors changed.','Background context excludes separately controlled patch state and target artwork claims.']};(a.output/'inputs.json').write_text(json.dumps(receipt,indent=2)+'\n');print({'animations':len(animations),'frames':len(resources)})
