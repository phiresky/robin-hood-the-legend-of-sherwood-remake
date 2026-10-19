"""Reconcile supplied canonical metadata without treating presence as refinement approval."""
from pathlib import Path
import json,hashlib,collections
L=Path('work/active/york/tree42-worker-resume-v1');I=L/'canonical-scope-input-oct19-v1';O=L/'scope-reconciliation-oct19-v1';O.mkdir(exist_ok=True)
for row in json.loads((I/'transfer.json').read_text()):assert hashlib.sha256((I/row['path']).read_bytes()).hexdigest()==row['sha256'],row['path']
scene=json.loads((I/'level-editor/library/scenes/york.rhlos-map.json').read_text());catalog=json.loads((I/'level-editor/refinement/catalogs/york.json').read_text());retention=json.loads((I/'level-editor/work/final/york/retention.json').read_text());refs={a['id']:a for a in scene['assetSources']+scene['sceneAssets']};retained={a['asset_id']:a for a in retention['assets']};descriptors={k:json.loads((I/'level-editor/library'/a['descriptor']).read_text())for k,a in refs.items()};owners=collections.defaultdict(set)
for aid,d in descriptors.items():
 for p in d.get('parts',[]):
  key=p.get('source_obstacle',p['node']);owners[str(key)].add(aid)
rows=[]
for g in catalog['groups']:
 parts=[]
 for p in g['parts']:
  key=p.get('obstacle',p.get('node'));parts.append({'source':key,'components':p.get('components'),'current_descriptor_owners':sorted(owners.get(str(key),[]))})
 rows.append({'asset_id':g['id'],'same_id_installed':g['id']in refs,'current_parts':parts,'retention_manifest_lists_asset':g['id']in retained,'private_approval_state':'NOT_ESTABLISHED_BY_CANONICAL_METADATA'})
retention_rows=[]
for k,a in retained.items():
 retention_rows.append({'asset_id':k,'current_model_matches_retention':refs.get(k,{}).get('model_sha256')==a['published_sha256'],'published_sha256':a['published_sha256'],'scope':'Historical approved static appearance only; retained files not transferred for independent replay.'})
report={'status':'CURRENT_CANONICAL_METADATA_RECONCILED_NOT_COMPLETION_CERTIFICATION','input_files':274,'installed_assets':len(refs),'placed_asset_sources':len(scene['assetSources']),'ground_assets':len(scene['sceneAssets']),'catalog_groups':len(rows),'same_id_installed_catalog_groups':sum(r['same_id_installed']for r in rows),'remapped_catalog_groups':[r for r in rows if not r['same_id_installed']],'unmatched_parts':[{'asset_id':r['asset_id'],**p}for r in rows for p in r['current_parts']if not p['current_descriptor_owners']],'retention':retention_rows,'retention_whole_map_complete':retention['whole_map_complete'],'source650_current_owners':sorted(owners['650']),'rows':rows,'limits':['Installed model references establish presence, not geometry/texture/motion approval.','Five historical retained assets match the current model references; retained file bytes and replay not available in this transfer.','Private staged approvals and mission-state completeness require current workflow receipts.','Source-obstacle mapping is coarse: split components may share ownership; no topology equivalence is claimed.'],'canonical_writes':False}
(O/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:v for k,v in report.items()if k not in ['rows','remapped_catalog_groups','unmatched_parts','retention','limits']},indent=2));print('unmatched_parts',len(report['unmatched_parts']))
