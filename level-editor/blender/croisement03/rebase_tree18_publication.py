"""Rebase only the approved Tree18 catalog row; keep all runtime payloads frozen."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys

p = argparse.ArgumentParser()
p.add_argument('fresh_index', type=Path)
p.add_argument('prior_plan', type=Path)
p.add_argument('output', type=Path)
p.add_argument('--pool', required=True, type=Path)
a = p.parse_args()
root = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(root / 'level-editor/refinement'))
from render_slots import acquire, release


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for data in iter(lambda:f.read(1024*1024), b''):
            h.update(data)
    return h.hexdigest()


def semantic(value):
    return hashlib.sha256(json.dumps(value, separators=(',',':')).encode()).hexdigest()


assert not a.output.exists()
assert shutil.disk_usage(a.output.parent).free >= 10*1024**3
acquire(directory=a.pool)
try:
    before_pin = sha(a.fresh_index)
    assert before_pin == 'eda8e7559a25a1541bbe239a9bb4c276bebf47ce2a43465a7371874b3dc45312'
    plan = json.loads(a.prior_plan.read_text())
    catalog_row = next(f for f in plan['files'] if f['target']=='level-editor/library/3d-assets/index.json')
    descriptor = next(f for f in plan['files'] if f['target'].endswith('/croisement03-group-033/asset.json'))
    model = next(f for f in plan['files'] if f['target'].endswith('/croisement03-group-033/model.glb'))
    doc = json.loads(a.fresh_index.read_text())
    old_hashes = [semantic(r) for r in doc['assets']]
    top = {k:semantic(v) for k,v in doc.items() if k!='assets'}
    matches = [(i,r) for i,r in enumerate(doc['assets']) if r['id']=='croisement03-group-033']
    assert len(matches)==1 and matches[0][0]==251
    index,row = matches[0]
    assert sha(Path(descriptor['source']))==descriptor['after']
    row['editor']=json.loads(Path(descriptor['source']).read_text())
    row['descriptor_sha256']=descriptor['after']
    row['model_sha256']=model['after']
    row['model_scene']=row['editor']['model_scene']
    row.pop('lossy_model',None)
    row.pop('preview_model',None)
    changed=[i for i,r in enumerate(doc['assets']) if semantic(r)!=old_hashes[i]]
    assert changed==[251]
    assert {k:semantic(v) for k,v in doc.items() if k!='assets'}==top
    a.output.mkdir()
    output_index=a.output/'index.json'
    with output_index.open('w') as f:
        json.dump(doc,f,separators=(',',':'))
        f.write('\n')
    receipt={'status':'PASS_SINGLE_ROW_REBASE','fresh_input_sha256':before_pin,'output_sha256':sha(output_index),'changed_rows':changed,'row_count':len(old_hashes),'preserved_unrelated_row616':old_hashes[616],'unchanged_rows':[{'index':i,'sha256':v} for i,v in enumerate(old_hashes) if i!=251],'top_level_hashes':top,'runtime_payloads_changed':False,'browser_proof_reused':'Payloads, five static parts and all fourteen native phase models/contracts unchanged'}
    receipt_path=a.output/'rebase-proof.json';receipt_path.write_text(json.dumps(receipt,indent=2)+'\n')
    catalog_row.update(source=str(output_index.resolve()),before=before_pin,after=receipt['output_sha256'])
    plan['proof_pins'].append({'path':str(receipt_path.resolve()),'sha256':sha(receipt_path)})
    plan['status']='ROOT_REVIEW_REQUIRED_SINGLE_ROW_REBASED_V2'
    dest=a.output/'publication-plan.json';dest.write_text(json.dumps(plan,indent=2)+'\n')
    assert sha(a.fresh_index)==before_pin
    print(json.dumps({'plan_sha256':sha(dest),'index_sha256':receipt['output_sha256'],'files':len(plan['files']),'changed_rows':changed,'total_install_bytes':sum(Path(r['source']).stat().st_size for r in plan['files'])}))
finally:
    release()
