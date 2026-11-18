"""Prepare a private three-house publication against a hash-guarded live library."""
from pathlib import Path
import argparse,copy,hashlib,json,shutil,struct,sys
R=Path(__file__).resolve().parents[3];B=R/'level-editor/work/active/york/five-approved-staging-oct20-v1'
sys.path.insert(0,str(R/'level-editor/refinement'))
from asset_index import write_asset_index
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
def dump(p,j):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(j,indent=2)+'\n')
def prepare(lib,out):
 lib=lib.resolve(strict=True);out=out.resolve();assert not out.exists();assert shutil.disk_usage(out.parent).free>=10*1024**3
 assert json.loads((B/'approved-geometry-comparison-v1.json').read_text())['status']=='PASS'
 report=json.loads((B/'three-static-export-v1/export-report.json').read_text());scene_path=lib/'scenes/york.rhlos-map.json';expected=B/'root-current-scene-rebase-v2.json';assert sha(scene_path)==sha(expected),'Current York scene changed; rebase deliberately'
 assert sha(expected)=='606e10663abf74c491361c2c129bbc34e040d09ed3c26469434220211cb07c42'
 old=json.loads(scene_path.read_text());scene=copy.deepcopy(old);records=[];payloads={};ids=[];out.mkdir()
 for row in report['rows']:
  aid=row['asset'];ids.append(aid);src=B/'three-static-export-v1/3d-assets'/aid;live=lib/'3d-assets/york'/aid;assert sha(live/'asset.json')==row['current_descriptor_sha256'];assert sha(live/'model.glb')==row['current_model_sha256'];assert sha(src/'model.glb')==row['model_sha256'];assert sha(src/'asset.json')==row['descriptor_sha256']
  dest=out/'assets'/aid;dest.mkdir(parents=True);payloads[aid]=dest
  raw=(src/'model.glb').read_bytes();n=struct.unpack_from('<I',raw,12)[0];g=json.loads(raw[20:20+n]);assert len(g['scenes'])==1;g['scenes'][0]['name']='default';chunk=json.dumps(g,separators=(',',':')).encode();chunk+=b' '*(-len(chunk)%4);tail=raw[20+n:];(dest/'model.glb').write_bytes(struct.pack('<4sII',b'glTF',2,20+len(chunk)+len(tail))+struct.pack('<II',len(chunk),0x4e4f534a)+chunk+tail)
  d=json.loads((live/'asset.json').read_text());incoming=json.loads((src/'asset.json').read_text());assert d['source_origin_scene']==incoming['source_origin_scene'];assert d['gameplay']==incoming['gameplay'];assert {x['node']for x in d['parts']}=={x['node']for x in incoming['parts']}
  d['resources']=[];d['model_scene']='default';d['model']='model.glb';d['bounds_local_scene']=incoming['bounds_local_scene'];d['components']=incoming['components'];dump(dest/'asset.json',d)
  ref=next(x for x in scene['assetSources']if x['id']==aid);assert ref['model_sha256']==sha(live/'model.glb');ref.update(model_sha256=sha(dest/'model.glb'),descriptor_sha256=sha(dest/'asset.json'),resources=[])
  for name in ['model.glb','asset.json']:records.append({'source':str(dest/name),'target':str(live/name),'old_sha256':sha(live/name),'new_sha256':sha(dest/name),'operation':'replace'})
  for name in ['preview.glb','preview.glb.receipt.json','lossy.glb','lossy.glb.receipt.json']:
   if (live/name).exists():records.append({'target':str(live/name),'old_sha256':sha(live/name),'operation':'remove_obsolete_derivative'})
 assert {k:v for k,v in scene.items()if k!='assetSources'}=={k:v for k,v in old.items()if k!='assetSources'}
 assert next(r for r in scene['assetSources'] if r['id']=='york-central-south-golden-timber-house')==next(r for r in old['assetSources'] if r['id']=='york-central-south-golden-timber-house')
 dump(out/'york.rhlos-map.json',scene);records.append({'source':str(out/'york.rhlos-map.json'),'target':str(scene_path),'old_sha256':sha(scene_path),'new_sha256':sha(out/'york.rhlos-map.json'),'operation':'replace'})
 private=out/'library';private.mkdir()
 for entry in lib.iterdir():
  if entry.name not in ['3d-assets','scenes']:(private/entry.name).symlink_to(entry,target_is_directory=entry.is_dir())
 (private/'scenes').mkdir();(private/'scenes/york.rhlos-map.json').symlink_to(out/'york.rhlos-map.json');(private/'3d-assets').mkdir()
 for entry in (lib/'3d-assets').iterdir():
  if entry.name not in ['york','index.json']:(private/'3d-assets'/entry.name).symlink_to(entry,target_is_directory=entry.is_dir())
 (private/'3d-assets/york').mkdir()
 for entry in (lib/'3d-assets/york').iterdir():(private/'3d-assets/york'/entry.name).symlink_to(payloads.get(entry.name,entry),target_is_directory=entry.is_dir())
 write_asset_index(private/'3d-assets')
 dump(out/'plan.json',{'status':'PRIVATE_STAGE_REQUIRES_STRICT_LOADER_AND_BROWSER','canonical_writes':False,'asset_ids':ids,'records':records,'index_policy':'Merge affected rows into current live index only under root publication transaction; preserve unrelated entries.','geometry_evidence':str(B/'approved-geometry-comparison-v1.json')})
 dump(out/'browser-request.json',{'map':'york','library':str(private),'map_document':str(out/'york.rhlos-map.json'),'asset_ids':ids,'required_checks':['Strict stored-map loading','All three group and part selections','Standalone creation palette','Saved map reload','Original camera and eight-view appearance against frozen worker evidence'],'approval_scope':'Existing geometry and appearance receipts; no fresh synthesis or approval','status':'ROOT_BROWSER_RUN_REQUIRED'})
 return out
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('library',type=Path);p.add_argument('output',type=Path);a=p.parse_args();print(prepare(a.library,a.output))
