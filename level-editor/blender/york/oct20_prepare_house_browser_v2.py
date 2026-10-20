"""Root-run strict loader validation and three-house production browser preparation."""
from pathlib import Path
import json,sys,subprocess,hashlib,os
R=Path(__file__).resolve().parents[3];B=R/'level-editor/work/active/york/five-approved-staging-oct20-v1';stage=B/'production-stage-v2';O=B/'production-browser-v2';assert not O.exists();O.mkdir()
sys.path.insert(0,str(R/'level-editor/refinement'))
from prepare_publication_browser import prepare
import stored_map
# Root executes this recipe with its installed pipeline dependencies.
LIVE_ROOT=Path.cwd();assert (LIVE_ROOT/'level-editor/library/scenes/york.rhlos-map.json').is_file()
stored_map.BRIDGE=LIVE_ROOT/'level-editor/pipeline/src/stored-map-bridge.ts'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
plan=json.loads((stage/'plan.json').read_text());ids=plan['asset_ids'];assert len(ids)==3
for row in plan['records']:
 if row.get('source'):assert sha(Path(row['source']))==row['new_sha256']
 assert sha(Path(row['target']))==row['old_sha256'],'Live target changed since stage'
subprocess.run(['node',str(LIVE_ROOT/'level-editor/blender/york/restart43_validate_static_stage.mjs'),str(stage/'york.rhlos-map.json'),str(stage/'library'),str(O/'strict-loader-result.json')],check=True)
source=O/'source-stage';source.mkdir();(source/'map-assets').symlink_to(stage/'library',target_is_directory=True);(source/'york.rhlos-map.json').symlink_to(stage/'york.rhlos-map.json')
# Preserve canonical york/asset paths in the scoped palette, with real directories for discovery.
for aid in ids:
 dest=source/'assets/york'/aid;dest.mkdir(parents=True)
 for name in ['model.glb','asset.json']:os.link(stage/'assets'/aid/name,dest/name)
from asset_index import discover_asset_index
discovered=discover_asset_index(source/'assets');assert all(r['descriptor'].startswith('york/')for r in discovered['assets']);assert {r['id']for r in discovered['assets']}==set(ids),'Scoped fallback asset discovery differs'
(O/'static-preflight.json').write_text(json.dumps({'status':'PASS','fallback_assets':sorted(r['id']for r in discovered['assets']),'source_stage_assets':str(source/'assets')},indent=2)+'\n')
scope=O/'scope.json';scope.write_text(json.dumps({'asset_ids':ids,'already_published':[],'required_patches':[]})+'\n');config=O/'config.json';result=prepare(source,scope,config,map_name='york',document_path=stage/'york.rhlos-map.json');j=json.loads(config.read_text());j['shared_module_url']='/@fs/'+str(LIVE_ROOT/'level-editor/shared/src/index.ts');j['scope_asset_ids']=ids;j['browser_profile_root']='/home/phire/.cache/yp20';j['reload_timeout_ms']=120000;j['cdp_timeout_ms']=120000
j['protected_live_files']={r['target']:r['old_sha256']for r in plan['records']};j['scope_note']='Full York document and source pins loaded; UI group/part selection and palette insertions limited to three approved house assets. Saved document reload remains complete.'
config.write_text(json.dumps(j,indent=2)+'\n');(O/'preparation-result.json').write_text(json.dumps(result,indent=2)+'\n');print(config)
