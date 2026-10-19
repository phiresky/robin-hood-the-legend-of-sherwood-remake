"""Reconcile transferred current scene ownership without inferring approval."""
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
BASE=ROOT/'level-editor/work/active/croisement03/canonical-scope-input-oct19-v1'
s=json.loads((BASE/'library/scenes/croisement03.rhlos-map.json').read_text())
rows=[]; owners={}
for asset in s['assetSources']+s['sceneAssets']:
 path=BASE/'library'/asset['descriptor']
 if not path.exists():path=BASE/'additional-context/level-editor/library'/asset['descriptor']
 assert path.exists(),path
 digest=hashlib.sha256(path.read_bytes()).hexdigest()
 assert digest==asset['descriptor_sha256'],asset['id']
 d=json.loads(path.read_text()); parts=[]
 for part in d.get('parts',[]):
  node=part['node'];parts.append(node)
  owners.setdefault(node,[]).append({'asset':asset['id'],'source_map':d.get('source_map'),'source_obstacle':part.get('source_obstacle')})
 rows.append({'asset':asset['id'],'source_map':d.get('source_map'),'descriptor_sha256':digest,'source_nodes':parts,'approval_and_completion':'not established by current descriptors'})
# A generic animation-node label can occur in independent reusable assets;
# report repeated names without automatically classifying them as collisions.
repeated={node:entries for node,entries in owners.items() if len(entries)>1}
report={'status':'CURRENT_DESCRIPTOR_OWNERSHIP_RECONCILED','placements':len(s['placements']),'placed_asset_sources':len(s['assetSources']),'scene_assets':len(s['sceneAssets']),'descriptors_verified':len(rows),'unique_source_node_labels':len(owners),'repeated_labels_requiring_identity_scope':repeated,'rows':rows,'whole_map_complete':False,'limitations':['Repeated generic animation names are not sufficient to prove duplicate native ownership.','No descriptor or model hash alone proves geometry, texture, state, or editable-retention completion.','Historical handoff supplied separately predates approved bridge/firewood publication; it is not a current task list.']}
(BASE/'worker-ownership-reconciliation-v2.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({k:v for k,v in report.items() if k not in ('rows','repeated_labels_requiring_identity_scope')},indent=2));print('Repeated labels:',list(repeated))
