"""Reconcile frozen logical groups against staged live descriptors without inferring completion."""
import argparse, hashlib, json
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('metadata',type=Path);p.add_argument('scope',type=Path);p.add_argument('output',type=Path);a=p.parse_args()
transfers=json.loads((a.metadata/'transfer.json').read_text())
for r in transfers:
 assert hashlib.sha256((a.metadata/r['path']).read_bytes()).hexdigest()==r['sha256'],r['path']
catalog=json.loads((a.metadata/'level-editor/work/active/croisement03/catalog.json').read_text())
current=json.loads((a.scope/'worker-ownership-reconciliation-v2.json').read_text())
index={}
for row in current['rows']:
 for node in row['source_nodes']:index.setdefault(node,[]).append(row['asset'])
rows=[]
for group in catalog['groups']:
 nodes=[f"building-{x['obstacle']:03d}" if 'obstacle' in x else x['node'] for x in group['parts']]
 owners={node:index.get(node,[]) for node in nodes}
 rows.append({'logical_group':group['id'],'nodes':owners,'missing_source_nodes':[k for k,v in owners.items() if not v],'multiple_owners':[k for k,v in owners.items() if len(v)>1],'installed_group_ids':sorted({v for vs in owners.values() for v in vs}),'completion':'UNPROVEN: ownership match is not approval, appearance, runtime or retention evidence'})
a.output.write_text(json.dumps({'status':'LOGICAL_TO_CURRENT_DESCRIPTOR_MAPPING','metadata_files_verified':len(transfers),'logical_groups':len(rows),'current_descriptors':len(current['rows']),'groups_with_missing_nodes':sum(bool(r['missing_source_nodes']) for r in rows),'groups_with_duplicate_owners':sum(bool(r['multiple_owners']) for r in rows),'rows':rows,'limits':['Catalog describes static logical groups; mission states, scenery and terrain require additional scope.','Missing nodes may be intentional state extraction; investigate before treating as defects.','No whole-map completion count inferred.']},indent=2)+'\n')
