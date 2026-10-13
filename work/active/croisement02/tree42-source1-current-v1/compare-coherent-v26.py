from pathlib import Path
import json,hashlib,argparse,importlib.util
import numpy as np
from PIL import Image
B=Path(__file__).resolve().parent;spec=importlib.util.spec_from_file_location('previous_comparator',B/'compare-prototype-v3.py');previous=importlib.util.module_from_spec(spec);spec.loader.exec_module(previous)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_text())
def evaluate(native,background,static,old,new,old_depth,new_depth):
 source=native[:,:,3]>0;assert not np.any(source&static);unimplicated=~source&~static;different=np.any(new!=old,axis=2);bg_bad=static&np.any(new!=background,axis=2);old_bg_correct=static&np.all(old==background,axis=2);depthdiff=old_depth!=new_depth
 return {'source1_native_pixels':int(source.sum()),'source1_rgba_mismatches':int((source&np.any(new!=native,axis=2)).sum()),'static_background_pixels':int(static.sum()),'static_background_rgba_mismatches':int(bg_bad.sum()),'previously_correct_background_pixels':int(old_bg_correct.sum()),'previously_correct_background_rgba_changed':int((old_bg_correct&different).sum()),'previously_correct_background_depth_changed':int((old_bg_correct&depthdiff).sum()),'unimplicated_rgba_changed':int((unimplicated&different).sum()),'unimplicated_depth_changed':int((unimplicated&depthdiff).sum()),'source1_existing_visible_depth_changed':int((source&(old[:,:,3]>0)&(new[:,:,3]>0)&depthdiff).sum()),'corrected_background_depth_changes':int((static&~old_bg_correct&depthdiff).sum()),'legacy_outside_source1_rgba_changes':int((~source&different).sum()),'legacy_outside_source1_depth_changes':int((~source&depthdiff).sum())}
def selftest():
 native=np.zeros((2,2,4),np.uint8);native[0,0]=[1,2,3,255];bg=np.zeros_like(native);bg[1,0]=[4,5,6,255];static=np.zeros((2,2),bool);static[1,0]=True;old=native.copy();new=old.copy();new[1,0]=bg[1,0];d=np.zeros((2,2),np.uint16);m=evaluate(native,bg,static,old,new,d,d);assert m['static_background_rgba_mismatches']==m['unimplicated_rgba_changed']==0 and m['legacy_outside_source1_rgba_changes']==1
 bad=new.copy();bad[1,1]=[9,9,9,255];assert evaluate(native,bg,static,old,bad,d,d)['unimplicated_rgba_changed']==1
 bad=new.copy();bad[0,0]=0;assert evaluate(native,bg,static,old,bad,d,d)['source1_rgba_mismatches']==1
 bad=new.copy();bad[1,0,0]=9;assert evaluate(native,bg,static,old,bad,d,d)['static_background_rgba_mismatches']==1
 depth=d.copy();depth[1,1]=1;assert evaluate(native,bg,static,old,new,d,depth)['unimplicated_depth_changed']==1
 old=new.copy();depth=d.copy();depth[1,0]=1;assert evaluate(native,bg,static,old,new,d,depth)['previously_correct_background_depth_changed']==1
 print('PASS6 strict source/static/unimplicated comparator regression cases')
def compare():
 packet=B/'coherent-owner-proof-v26';oldpath=B/'prototype-proof-v3/browser-v1';newpath=packet/'browser-v1';out=B/'coherent-owner-actual-comparison-v26';assert not out.exists(),'Preserve old comparison; use a new version'
 for root in[oldpath,newpath]:assert read(root/'process-final.json')['exitCode']==0
 old=read(oldpath/'manifest.json');new=read(newpath/'manifest.json');requests=read(packet/'requests.json');scope=read(B/'static-background-scope-v3/scope.json');proof=read(B/'coherent-owner-body-v26/saved-topology-and-representation-proof.json')
 for path,expected in scope['pins'].items():assert sha(Path(path))==expected
 for key in ['owner','source','profile','source_bounds','camera','alpha']:assert old[key]==new[key]
 assert old['receiver']['sha256']==new['receiver']['sha256']==sha(B/'input/receiver-qualification.json')
 src=Path(read(B/'input/qualification.json')['rhs_profile']['manifest']['path']);profile=next(p for p in read(src)['profiles']if p['name']==new['profile']);sourcepins={p['path']:p['sha256']for p in read(B/'review-v1/comparison.json')['pins']};rows=[];inputs=[]
 assert len(old['rows'][0]['frames'])==len(new['rows'][0]['frames'])==len(requests)==14
 for phase,(a,b,req)in enumerate(zip(old['rows'][0]['frames'],new['rows'][0]['frames'],requests)):
  for key in ['source_delay','source_distance','source_offset','source_sound','render_offset']:assert a[key]==b[key]
  for key in ['clip','clip_time_seconds','placement_sha256']:assert a['provenance'][key]==b['provenance'][key]
  model=B/'coherent-owner-body-v26'/req['model']['path'];assert sha(model)==req['model']['sha256']==proof['rows'][phase]['sha256']==b['provenance']['model_sha256']
  sourceframe=profile['rows'][0]['frames'][phase];source=src.parent/profile['name']/profile['rows'][0]['path']/sourceframe['file'];assert sha(source)==sourcepins[str(source)];im=np.array(Image.open(source).convert('RGBA'));rgb=im[:,:,:3].astype(np.uint16);packed=((rgb[:,:,0]>>3)<<11)|((rgb[:,:,1]>>2)<<5)|(rgb[:,:,2]>>3);im[:,:,3]=(((packed!=0x7c0)&(packed!=0x1f)&(im[:,:,3]>=128))*255).astype(np.uint8);canvas=Image.new('RGBA',(368,357));canvas.paste(Image.fromarray(im),(31+int(sourceframe['offset_x']),34+int(sourceframe['offset_y'])));native=np.array(canvas);assert np.array_equal(native,np.array(Image.open(B/f'review-v1/native-{phase:02}.png')))
  background=np.zeros_like(native);static=np.zeros(native.shape[:2],bool)
  for p in scope['rows'][phase]['points']:
   assert p['independent_contributor']=='background';x,y=p['xy'];background[y,x]=p['background_rgba'];static[y,x]=True
  before=previous.sampled(oldpath,a,'color');after=previous.sampled(newpath,b,'color');bd=previous.sampled(oldpath,a,'depth');ad=previous.sampled(newpath,b,'depth');row={'phase':phase,**evaluate(native,background,static,before,after,bd,ad)};required=['source1_rgba_mismatches','static_background_rgba_mismatches','previously_correct_background_rgba_changed','previously_correct_background_depth_changed','unimplicated_rgba_changed','unimplicated_depth_changed'];row['strict_pass']=all(row[k]==0 for k in required);rows.append(row)
  for root,frame in[(oldpath,a),(newpath,b)]:
   for key in['color','depth']:inputs.append({'path':str(root/frame[key]['path']),'sha256':frame[key]['sha256']})
 out.mkdir();result={'status':'ACTUAL_SCOPED_SOURCE_STATIC_PRESERVATION_PASS'if all(r['strict_pass']for r in rows)else'ACTUAL_SCOPED_SOURCE_STATIC_PRESERVATION_FAIL','rows':rows,'inputs':inputs,'scope':'Independent native source1 unchanged. Independently proven static-background footprint of corrected inferred backs is compared to native background; old wrong background colors are reported rather than enforced. All other actual RGBA/depth and already-correct background depth must remain exact.','legacy_outside_differences_retained':True,'remaining_qualification':['Physical geometry and final appearance review','Explicit runtime source/static ownership integration','Whole-mission native contributor/actor sorting']};(out/'comparison.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
if __name__=='__main__':
 parser=argparse.ArgumentParser();parser.add_argument('--self-test',action='store_true');args=parser.parse_args();selftest()if args.self_test else compare()
