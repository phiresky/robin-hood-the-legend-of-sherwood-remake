"""Prepare a private real-editor audit scoped to eight changed houses."""
from pathlib import Path
import json,hashlib,os,sys
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';O=L/'eight-house-browser-packet-oct20-v1';P=O/'private-library';sha=lambda p:hashlib.file_digest(p.open('rb'),'sha256').hexdigest()
for folder in ['startup-york-input-oct20-v1','game-data-index-input-oct20-v1']:
 I=L/folder;transfer=json.loads((I/'transfer.json').read_text());rows=transfer['files']if isinstance(transfer,dict)else transfer
 for r in rows:
  p=I/r['path'];assert sha(p)==r['sha256'];dest=P/Path(r['path']).relative_to('level-editor/library');dest.parent.mkdir(parents=True,exist_ok=True)
  if not dest.exists():os.link(p,dest)
  assert sha(dest)==r['sha256']
source=L/'eight-house-integration-scope-oct20-v1/proposed-york.rhlos-map.json';dest=P/'scenes/york.rhlos-map.json';dest.parent.mkdir(exist_ok=True)
if not dest.exists():os.link(source,dest)
assert sha(source)==sha(dest)
sys.path.insert(0,str(R/'level-editor/refinement'));from scene_manifest import scene_metadata
from prepare_publication_browser import bound_patches
from stored_map import expand_document
stored=json.loads(source.read_text());expanded=expand_document(P,stored);metadata=scene_metadata(P,expanded);index=json.loads((P/'3d-assets/index.json').read_text());assets=index['assets'];scope=json.loads((L/'eight-house-integration-scope-oct20-v1/scope.json').read_text());ids=[r['asset_id']for r in scope['assets']];assert len(ids)==8
files=[{'path':str(p.relative_to(P)),'url':'/@fs/'+str(p),'sha256':sha(p)}for p in sorted(P.rglob('*'))if p.is_file()]
# The unmodified app renders all context assets. Only changed-house UI interactions are scoped.
original=R/'level-editor/refinement/browser/publication-check.js';script=original.read_text();script=script.replace(' const config=window.__publicationConfig;'," const config=window.__publicationConfig;\n const interactionIds=new Set(config.interaction_asset_ids);\n if(interactionIds.size!==8)throw Error('Expected exactly eight changed houses');")
script=script.replace(" window.__publicationPhase={phase:'map-ready',groundMeshes,groundTextures};", " click('Game camera');await sleep(1000);\n window.__publicationPhase={phase:'map-ready',groundMeshes,groundTextures};")
script=script.replace(" for(const [index,group]of selectionGroups.entries()){", " assert(selectionGroups.filter(group=>interactionIds.has(group.id)).length===8,'Eight changed groups exist');\n for(const [index,group]of selectionGroups.entries()){\n  if(!interactionIds.has(group.id))continue;")
script=script.replace(" for(const [index,asset]of config.expected.assets.entries()){", " for(const [index,asset]of config.expected.assets.filter(asset=>interactionIds.has(asset.id)).entries()){")
script=script.replace(" let doc=await save();", " assert(inserted.length===8,'All eight changed houses inserted');\n let doc=await save();")
script=script.replace('every map group and owned part selectable through actual editor controls','all eight changed house groups and their owned parts selectable through actual editor controls').replace('All standalone Add actions select named logical groups; ground cannot be inserted','all eight changed house Add actions select named logical groups; unchanged context loaded but not reinserted')
script=script.replace("sourceReferences:doc.assetSources,patchChecks", "interactionAssetIds:[...interactionIds],sourceReferences:doc.assetSources,patchChecks")
(O/'publication-check.js').write_text(script)
runner=R/'level-editor/refinement/browser/verify_publication.mjs';runner_text=runner.read_text().replace("'../../app/tests/cdp.mjs'",repr(str(R/'level-editor/app/tests/cdp.mjs')));(O/'verify_publication.mjs').write_text(runner_text)
generated={}
for material in metadata.get('materials',[]):
 identity=material.get('extras',{}).get('generated_source_sha256')
 if identity:generated[identity]=generated.get(identity,0)+1
runtime={}
for folder in ['level-editor/app/src','level-editor/app/public','level-editor/shared/src','wasm-www/src']:
 for p in (R/folder).rglob('*'):
  if p.is_file():runtime[str(p)]=sha(p)
for name in ['level-editor/app/index.html','level-editor/app/package.json','level-editor/app/vite.config.ts','level-editor/app/tests/cdp.mjs','level-editor/shared/package.json','package.json','pnpm-lock.yaml','level-editor/refinement/browser/vite.audit.config.mts']:
 p=R/name
 if p.is_file():runtime[str(p)]=sha(p)
for p in [O/'publication-check.js',O/'verify_publication.mjs']:runtime[str(p)]=sha(p)
(O/'runtime-source-pins.json').write_text(json.dumps(runtime,indent=2)+'\n')
config={'map':'york','mode':'private-scoped-current-context','files':files,'interaction_asset_ids':ids,'shared_module_url':'/@fs/'+str(R/'level-editor/shared/src/index.ts'),'expected':{'groups':len(expanded['groups']),'parts':len(expanded['objects']),'ungrouped_parts':sum(not x.get('group')for x in expanded['objects']),'width':expanded['size'][0],'assets':assets,'base_asset_ids':[e['id']for e in assets],'new_asset_ids':ids,'generated_materials':generated,'required_patches':sorted(bound_patches(metadata['nodes'],expanded))},'stage':str(O),'protected_live_files':runtime,'viewport':{'width':2100,'height':1200},'audit_timeout_ms':900000,'reload_timeout_ms':180000,'cdp_timeout_ms':120000,'browser_profile_root':str(O/'browser-profile'),'scope':'Eight-house static integration, full current scene/terrain/patch context; no imported mission actors or mission runtime parity claim.','known_context_limitations':json.loads((O/'context-derivative-validation.json').read_text())['preview_source_mismatches']}
(O/'config.json').write_text(json.dumps(config,indent=2)+'\n');(O/'scoped-harness-changes.json').write_text(json.dumps({'original_check_sha256':sha(original),'scoped_check_sha256':sha(O/'publication-check.js'),'original_runner_sha256':sha(runner),'scoped_runner_sha256':sha(O/'verify_publication.mjs'),'changes':['UI select/insert scope restricted to exactly8 changed houses; all source/context hash and loading/patch checks retained.','Game camera selected before first overview screenshot.','Runner import path rebound to same current CDP helper; execution otherwise unchanged.'],'browser_launched':False},indent=2)+'\n');print(json.dumps({'files':len(files),'runtime_source_files':len(runtime),'groups':config['expected']['groups'],'parts':config['expected']['parts'],'palette':len(assets),'interaction_assets':8,'required_patches':len(config['expected']['required_patches'])}))
