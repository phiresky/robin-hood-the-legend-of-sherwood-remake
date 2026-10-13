from pathlib import Path
import copy,hashlib,importlib.util,json,shutil
I=Path(__file__).resolve().parent
h=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
read=lambda p:json.loads(Path(p).read_text())
write=lambda p,v:Path(p).write_text(json.dumps(v,indent=2)+'\n')
pin=lambda p:{'path':str(p),'sha256':h(p)}
s=importlib.util.spec_from_file_location('scope',I/'scoped-catalog-rebase-v1.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
O=I/'browser-full-catalog-v4';O.mkdir(exist_ok=False)
review_path=I/'browser-full-catalog-v2/index.json';current_path=I/'root-current-catalog-oct14-v2/index.json'
assert h(current_path)=='2c2439003e3c3977fc42adfc00dafa2ae127ee124f3dab48e7fed5cbf7348187'
review=read(review_path);current=read(current_path)
packet=I/'eight-mission-browser-v15';deps_path=packet/'root-input/dependencies.json';deps=read(deps_path)
doc_paths=[Path(deps['scenes/croisement02.rhlos-map.json']['path'])]
descriptor=I.parent/'canonical-snapshot-v88/library/3d-assets/croisement02/croisement02-tree-42/asset.json'
expected=copy.deepcopy(m.rows(review)['croisement02-tree-42']);expected.update(editor=read(descriptor),descriptor_sha256=h(descriptor))
expected_path=O/'expected-tree42-before.json';write(expected_path,expected)
protected=m.protected_ids(review,[read(p) for p in doc_paths],deps)
rebased,report=m.rebase(review,current,protected,expected)
output=O/'index.json';output.write_text(json.dumps(rebased,separators=(',',':')));assert output.stat().st_size<450_000_000
scope={'reviewed':pin(review_path),'current':pin(current_path),'expected_tree42_before':pin(expected_path),'documents':[pin(p) for p in doc_paths],'dependencies':pin(deps_path),'output':pin(output),'report':report}
write(O/'verification.json',scope)
proposal=read(I/'publication-v3/publication-transaction-v3.json');row=next(r for r in proposal['writes'] if r['destination']=='3d-assets/index.json');row.update(source=str(output),sha256=h(output),expected_before=h(current_path));proposal['catalog_scoped_rebase']=pin(O/'verification.json');proposal['proof_pins'][str(O/'verification.json')]=h(O/'verification.json');proposal['status']='SCOPED_SEMANTIC_REBASE_PENDING_BROWSER_AND_ROOT_AUTHORITY';Q=I/'publication-v3/publication-transaction-v5.json';write(Q,proposal)
D=I/'root-transaction-v5';D.mkdir(exist_ok=False)
for name in ['publish.py','test_publish.py','test_evidence.py','README.txt']:shutil.copyfile(I/'root-transaction-v3'/name,D/name)
shutil.copytree(I/'root-transaction-v3/shared-core',D/'shared-core');shutil.copyfile(I/'scoped-catalog-rebase-v1.py',D/'scoped_catalog.py')
plan=read(I/'root-transaction-v3/plan.json');plan['proposal']=pin(Q);plan['catalog_scoped_rebase']=pin(O/'verification.json');plan['scoped_validator']=pin(D/'scoped_catalog.py');r=next(r for r in plan['records'] if r['target'].endswith('/3d-assets/index.json'));r.update(source=str(output),new_sha256=h(output),old_sha256=h(current_path));plan['status']='PRIVATE_V5_SCOPED_CATALOG_REBASE_PENDING_BROWSER_AND_ROOT_AUTHORITY';write(D/'plan.json',plan)
p=D/'publish.py';text=p.read_text();needle="catalog=next(r for r in plan['records']if r['target'].endswith('/3d-assets/index.json'));check(consumed.get(catalog['source'])==catalog['new_sha256'],'Browser did not consume exact publication catalog')";assert needle in text;text=text.replace(needle,"catalog_gate(plan,consumed)")
helper='''def catalog_gate(plan,consumed):
 catalog=next(r for r in plan['records']if r['target'].endswith('/3d-assets/index.json'))
 if consumed.get(catalog['source'])==catalog['new_sha256']:return
 proof=plan.get('catalog_scoped_rebase');check(proof is not None,'Exact catalog or scoped proof required');pins({proof['path']:proof['sha256']});scope=read(proof['path'])
 validator=plan['scoped_validator'];pins({validator['path']:validator['sha256']});spec=importlib.util.spec_from_file_location('tree42_scoped_catalog',validator['path']);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
 for entry in [scope['reviewed'],scope['current'],scope['expected_tree42_before'],scope['dependencies'],scope['output'],*scope['documents']]:pins({entry['path']:entry['sha256']})
 check(consumed.get(scope['reviewed']['path'])==scope['reviewed']['sha256'],'Browser did not consume scoped reviewed catalog')
 check(scope['output']=={'path':catalog['source'],'sha256':catalog['new_sha256']},'Scoped output differs from publication')
 check(scope['current']['sha256']==catalog['old_sha256'],'Scoped baseline differs from destination guard')
 reviewed=read(scope['reviewed']['path']);current=read(scope['current']['path']);dependencies=read(scope['dependencies']['path']);documents=[read(e['path']) for e in scope['documents']]
 for entry in scope['documents']:check(consumed.get(entry['path'])==entry['sha256'],'Scope document was not consumed by browser')
 protected=module.protected_ids(reviewed,documents,dependencies)
 output,report=module.rebase(reviewed,current,protected,read(scope['expected_tree42_before']['path']))
 check(report==scope['report'],'Scoped semantic receipt differs')
 check(output==read(catalog['source']),'Publication catalog does not preserve current unrelated rows')
 return True

'''
text=text.replace('def browser_gate(kind,evidence,review,plan):',helper+'def browser_gate(kind,evidence,review,plan):');p.write_text(text)
write(D/'handoff.json',{'status':'PRIVATE_V5_SCOPED_REBASE_BROWSER_PENDING','proposal':pin(Q),'plan':pin(D/'plan.json'),'executor':pin(p),'validator':pin(D/'scoped_catalog.py'),'semantic_receipt':pin(O/'verification.json'),'protected_assets':len(protected),'unrelated_changed_ids':report['unrelated_changed_ids'],'canonical_writes':False})
print(json.dumps({'protected_assets':len(protected),'unrelated_changed_ids':report['unrelated_changed_ids'],'output':pin(output)}))
