"""Expand the candidate with production stored-map code and exact descriptor pins."""
from pathlib import Path
import json,os,hashlib,sys
L=Path('work/active/york/tree42-worker-resume-v1');O=L/'eight-house-browser-packet-oct20-v1';C=L/'canonical-scope-input-oct19-v1/level-editor/library';B=L/'eight-house-binaries-oct20-v1';scope=json.loads((L/'eight-house-integration-scope-oct20-v1/scope.json').read_text());P=O/'private-library';P.mkdir(exist_ok=True)
refs=json.loads((O/'scene-consumption.json').read_text())
for row in refs:
 source=row.get('available_path')
 if not source:continue
 dest=P/row['library_path'];dest.parent.mkdir(parents=True,exist_ok=True);source=Path(source)
 if not dest.exists():os.link(source,dest)
 assert hashlib.sha256(dest.read_bytes()).hexdigest()==row['sha256']
sys.path.insert(0,'level-editor/refinement');from stored_map import expand_document,store_document
candidate=L/'eight-house-integration-scope-oct20-v1/proposed-york.rhlos-map.json';doc=json.loads(candidate.read_text());expanded=expand_document(P,doc);roundtrip=store_document(P,expanded);assert roundtrip==doc,'Stored-map roundtrip changed candidate document'
(O/'expanded-document.json').write_text(json.dumps(expanded,indent=2)+'\n')
report={'status':'PASS_PRODUCTION_STORED_MAP_EXPANSION_AND_EXACT_ROUNDTRIP','input_sha256':hashlib.sha256(candidate.read_bytes()).hexdigest(),'groups':len(expanded['groups']),'parts':len(expanded['objects']),'ungrouped_parts':sum(not x.get('group')for x in expanded['objects']),'scene_pins_unchanged':True,'limits':'Metadata and descriptor-backed expansion only; does not load missing surrounding models or prove editor rendering.'};(O/'document-validation.json').write_text(json.dumps(report,indent=2)+'\n');print(report)
