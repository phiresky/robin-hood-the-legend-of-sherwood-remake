"""Reconcile installed Tree18 against pinned map identities; no descriptor-only completion claims."""
from pathlib import Path
import collections
import hashlib
import json
ROOT=Path(__file__).resolve().parents[3]
A=ROOT/'level-editor/work/active/croisement03'
B=A/'recovery-oct12-v1'
stage=B/'tree18-approved-seven-loops-v4/library'
scene=json.loads((stage/'scenes/croisement03.rhlos-map.json').read_text())
ret=json.loads((B/'tree18-root-publication-v1/final-overlay/retention.json').read_text())
retained={a['asset_id']:a for a in ret['assets']}
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
rows=[]
owners=collections.defaultdict(list)
for source in scene['assetSources']+scene['sceneAssets']:
    candidates=[stage/source['descriptor'],A/'canonical-scope-input-oct19-v1/library'/source['descriptor'],A/'root-canonical-transfer-oct20-v1'/source['descriptor'],A/'canonical-scope-input-oct19-v1/additional-context/level-editor/library'/source['descriptor']]
    path=next(p for p in candidates if p.is_file())
    assert sha(path)==source['descriptor_sha256'],source['id']
    desc=json.loads(path.read_text())
    obstacles=[p['source_obstacle'] for p in desc.get('parts',[]) if p.get('source_obstacle') is not None]
    for obstacle in obstacles:owners[obstacle].append(source['id'])
    receipt=retained.get(source['id'])
    matched=bool(receipt and receipt.get('published_sha256')==source['model_sha256'])
    rows.append({'id':source['id'],'descriptor_sha256':source['descriptor_sha256'],'model_sha256':source['model_sha256'],'source_obstacles':obstacles,'status':'RETAINED_SCOPED_PUBLICATION' if matched else 'COMPLETION_NOT_ESTABLISHED_BY_AVAILABLE_FINAL_RETENTION','retention_entry':bool(receipt),'retention_hash_matches':matched})
groups=json.loads((A/'root-metadata-oct20-v1/level-editor/work/active/croisement03/catalog.json').read_text())['groups']
byid={r['id']:r for r in rows}
logical=[]
for group in groups:
    ids=sorted({asset for part in group['parts'] for asset in owners[part['obstacle']]})
    covered=bool(ids) and all(byid[i]['retention_hash_matches'] for i in ids)
    logical.append({'id':group['id'],'parts':[p['obstacle'] for p in group['parts']],'current_owner_assets':ids,'all_owner_assets_retained':covered,'scope':'Logical native grouping; a larger shared descriptor may cover other groups. Not a separate completion denominator.'})
report={'status':'POST_TREE18_PINNED_INVENTORY_PENDING_ROOT_LIVE_BROWSER','canonical_install_authority':'Root publication job12566 terminal0; installed hash verification job29842 reported running. Worker used exact installed payload pins, not direct canonical reads.','map_sources':len(rows),'placement_sources':len(scene['assetSources']),'terrain_sources':len(scene['sceneAssets']),'retained_scoped_published_assets':sum(r['retention_hash_matches'] for r in rows),'without_matching_final_retention':sum(not r['retention_hash_matches'] for r in rows),'logical_native_groups':len(logical),'rows':rows,'logical_groups':logical,'priority_open_work':[{'scope':'bank source ownership','remaining_never_animated_candidate_pixels':22892,'proposed_addition_pixels':5755,'proposal':'bank-combined-source-review-v1/review-card.json','state':'Root visually reviewed; explicit assignment approval not received by worker; remaining candidate pixels include foliage/wood, not all stone.'},{'scope':'Tree01','state':'147 source bark samples approved and native presentation scoped proof passed; complete wood/crown/runtime publication remains separate. No whole-tree completion claim.'},{'scope':'log native motion','state':'Transferred correction handoff exists; installed native binding completion not established by supplied final retention.'},{'scope':'remaining native parts, scenery, ground and states','state':'Use per-owner rows; absence of final retention means evidence reconciliation required, not necessarily no prior work.'}],'whole_map_complete':False,'limits':['9 retained scoped publications cannot be called9 complete logical groups: denominators differ.','Historical static retained assets do not establish all mission/applied states.','Tree18 live browser confirmation pending root execution.']}
(B/'post-tree18-current-inventory-oct20-v1.json').write_text(json.dumps(report,indent=2)+'\n')
print({k:report[k] for k in ['map_sources','placement_sources','retained_scoped_published_assets','without_matching_final_retention','logical_native_groups']})
