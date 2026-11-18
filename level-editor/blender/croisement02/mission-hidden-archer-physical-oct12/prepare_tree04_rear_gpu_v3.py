"""Freeze a root-only requalification request after material-only rear transfer."""
from pathlib import Path
import copy,hashlib,json,shutil
ROOT=Path(__file__).resolve().parents[4];BASE=ROOT/'level-editor/work/active/croisement02/connected-sprig-candidate-v12';OLD=BASE/'extraction-browser-v6';TRANSFER=BASE/'rear-texture-transfer-v2';OUT=TRANSFER/'root-gpu-v2';OUT.mkdir(exist_ok=False)
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
request=json.loads((OLD/'browser-request.json').read_text());pins=request['pins'];assert all(Path(p).exists()and sha(p)==h for p,h in pins.items())
config=json.loads((OLD/'config.json').read_text());transfer=json.loads((TRANSFER/'report.json').read_text())
for frame in config['frames']:
 row=transfer['models'][frame['frame']];p=Path(row['path']);assert sha(p)==row['sha256'];frame['model']={'path':str(p),'sha256':sha(p)};pins[str(p)]=sha(p)
 old_components=Path(frame['components']['path']);roles=json.loads(old_components.read_text());assert sha(old_components)==frame['components']['sha256'];assert roles['owner']==config['owner'];assert roles['version']==1;roles['model_sha256']=sha(p);new_components=OUT/f"components-{frame['frame']:02}.json";new_components.write_text(json.dumps(roles,indent=2)+'\n');frame['components']={'path':str(new_components),'sha256':sha(new_components)};pins[str(new_components)]=sha(new_components)
 assert roles['model_sha256']==frame['model']['sha256'] and roles['owner']['kind']=='map-animation' and roles['owner']['index']==config['owner']['index'] and roles['owner']['sha256']==config['owner']['sha256']
 assert roles['components']==json.loads(old_components.read_text())['components']
config['scope']+=' Recheck exact source pixels after material-only inferred rear RGB transfer; unchanged source domains and original front/alpha/UV arrays.'
config_path=OUT/'config.json';config_path.write_text(json.dumps(config,indent=2)+'\n');pins[str(config_path)]=sha(config_path)
for name in ['admit.py','exclusive_pool.py']:
 shutil.copyfile(OLD/name,OUT/name);pins[str(OUT/name)]=sha(OUT/name)
for p in [TRANSFER/'report.json',TRANSFER/'rear-0.png',TRANSFER/'rear-1.png',BASE/'unknown-texture-input-v2/approved-generation-v1/user-approval-next36.json',Path(__file__)]:pins[str(p)]=sha(p)
request['pins']=pins;request['config']={'path':str(config_path),'sha256':sha(config_path)};request['scope']='All14 actual GPU owner/full/extracted source comparisons after approved-input rear fill. Original source domain, front materials, UVs, alpha, geometry and morphs retained. Forty-three atlas texels use short generated RGB continuation; appearance approval separate.'
(OUT/'source-family-precheck.json').write_text(json.dumps(dict(status='PASS_ALL14_MODEL_HASH_AND_OWNER_FAMILY_IDENTITIES',frames=14,owner=config['owner'],components_unchanged=True,source_domains_unchanged=True,correction='New per-frame manifests bind the transferred model hashes; previous failed packet retained unchanged.'),indent=2)+'\n')
pins[str(OUT/'source-family-precheck.json')]=sha(OUT/'source-family-precheck.json')
(OUT/'browser-request.json').write_text(json.dumps(request,indent=2)+'\n');print(OUT,len(pins))
