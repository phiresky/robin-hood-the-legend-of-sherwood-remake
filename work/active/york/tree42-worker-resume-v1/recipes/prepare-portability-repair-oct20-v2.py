from pathlib import Path
import ast,hashlib,json,shutil,sys,importlib
L=Path('work/active/york/tree42-worker-resume-v1');old=L/'eight-house-durable-retention-plan-oct20-v1';out=L/'eight-house-portability-repair-oct20-v2';out.mkdir(exist_ok=True)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,v):p.write_text(json.dumps(v,indent=2)+'\n')
assert sha(old/'plan.json')=='9a83f815b1e1201682996952b868c3243e52eb8cb680bc68573c304831d82e24'
manifest=json.loads((old/'portable-manifest.json').read_text());source=Path('level-editor/pipeline/split_scene_assets.py');dest=out/'split_scene_assets.py';shutil.copyfile(source,dest)
row={'path':'tools/pipeline/split_scene_assets.py','sha256':sha(dest),'bytes':dest.stat().st_size,'roles':['Dynamic scene_manifest loader dependency; stdlib-only splitter imported by standalone local_states export']}
manifest['files'].append(row)
write(out/'portable-manifest.json',manifest)
# Audit the exact imports evaluated along the standalone export entry point.
mods=['blender/export_editor.py','asset_index.py','blender/patch_material_export.py','blender/catalog_schema.py','blender/publication_contract.py','unify_map_assets.py','canonical_assets.py','scene_manifest.py']
files=[]
for rel in mods:
 p=Path('level-editor/refinement')/rel;t=ast.parse(p.read_text());files.append({'path':'tools/refinement/'+rel,'sha256':sha(p),'imports':[ast.unparse(n) for n in ast.walk(t) if isinstance(n,(ast.Import,ast.ImportFrom))]})
# Import the non-Blender side from a tiny, relocated tools tree: no source checkout fallback.
probe=out/'import-probe';(probe/'tools/refinement').mkdir(parents=True,exist_ok=True);(probe/'tools/pipeline').mkdir(exist_ok=True)
for rel in ['asset_index.py','unify_map_assets.py','canonical_assets.py','scene_manifest.py']:shutil.copyfile(Path('level-editor/refinement')/rel,probe/'tools/refinement'/rel)
shutil.copyfile(source,probe/'tools/pipeline/split_scene_assets.py');sys.path.insert(0,str((probe/'tools/refinement').resolve()));u=importlib.import_module('unify_map_assets');sm=importlib.import_module('scene_manifest');assert Path(sm._splitter.__file__).resolve()==(probe/'tools/pipeline/split_scene_assets.py').resolve()
# Operational manifest values contain no absolute asset paths; historical records are provenance only.
for r in manifest['files']:assert not Path(r['path']).is_absolute() and '..' not in Path(r['path']).parts
write(out/'dependency-audit.json',{'status':'PASS_RELOCATED_DYNAMIC_IMPORT_AND_STATIC_STANDALONE_PATH_AUDIT','modules':files,'dynamic_loader':{'caller':'tools/refinement/scene_manifest.py','expression':"Path(__file__).resolve().parents[1] / 'pipeline/split_scene_assets.py'",'resolved_target':row},'probe_imports':['unify_map_assets','canonical_assets','scene_manifest','split_scene_assets'],'operational_config':'portable-manifest.json resolved from bundle root; asset editable paths bundle-relative. Existing packed IMAGE assertion forbids external image dependence. Standalone export passes asset_id and no level, bypassing full-map stored_map/local_map_export and scene JSON conversion paths. patch_material_export parses object custom properties, not external JSON. Export writes model.glb and asset.json to explicit output; no config JSON dependency on this branch.','blender_export_retest':'PENDING_ROOT_OWNED_NEW_OUTPUT; this probe is not a fresh Blender export.'})
plan={'status':'ROOT_REVIEW_READY_ADDITIVE_PORTABILITY_REPAIR','base_plan_sha256':sha(old/'plan.json'),'destination_bundle_root':'level-editor/work/final/york/eight-houses-oct20-v1/bundle','writes':[{'source':str(dest),'path':row['path'],'sha256':row['sha256'],'before_sha256':None},{'source':str(out/'portable-manifest.json'),'path':'portable-manifest.json','sha256':sha(out/'portable-manifest.json'),'before_sha256':sha(old/'portable-manifest.json')}],'unchanged_payload_files':904,'new_payload_count':905,'scope':'Add missing dynamic loader only; replace operational manifest with exact old rows plus one. All editable, approval, raw, exported, runner and exporter bytes unchanged. Retain original manifest and failure logs outside operational bundle. Add source and audit pins to final retention without replacing historical entries.','audit':{'path':str(out/'dependency-audit.json'),'sha256':sha(out/'dependency-audit.json')},'retry':'Root only: unchanged portable-tools/run.py, existing canonical pool, new fresh-portable-export-v2/<asset-id> output for all eight assets. Preserve failed v1. Fresh semantic/hash comparison remains required.'}
write(out/'plan.json',plan);print(json.dumps({'plan':str(out/'plan.json'),'sha256':sha(out/'plan.json'),'audit':plan['audit'],'new_payload_count':905}))
