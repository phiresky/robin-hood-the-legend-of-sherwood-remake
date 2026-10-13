"""Freeze a root-only requalification request after material-only rear transfer."""
from pathlib import Path
import copy,hashlib,json,shutil
ROOT=Path(__file__).resolve().parents[4];BASE=ROOT/'level-editor/work/active/croisement02/connected-sprig-candidate-v12';OLD=BASE/'extraction-browser-v6';TRANSFER=BASE/'rear-texture-transfer-v2';OUT=TRANSFER/'root-gpu-v1';OUT.mkdir(exist_ok=False)
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
request=json.loads((OLD/'browser-request.json').read_text());pins=request['pins'];assert all(Path(p).exists()and sha(p)==h for p,h in pins.items())
config=json.loads((OLD/'config.json').read_text());transfer=json.loads((TRANSFER/'report.json').read_text())
for frame in config['frames']:
 row=transfer['models'][frame['frame']];p=Path(row['path']);assert sha(p)==row['sha256'];frame['model']={'path':str(p),'sha256':sha(p)};pins[str(p)]=sha(p)
config['scope']+=' Recheck exact source pixels after material-only inferred rear RGB transfer; unchanged source domains and original front/alpha/UV arrays.'
config_path=OUT/'config.json';config_path.write_text(json.dumps(config,indent=2)+'\n');pins[str(config_path)]=sha(config_path)
for name in ['admit.py','exclusive_pool.py']:
 shutil.copyfile(OLD/name,OUT/name);pins[str(OUT/name)]=sha(OUT/name)
for p in [TRANSFER/'report.json',TRANSFER/'rear-0.png',TRANSFER/'rear-1.png',BASE/'unknown-texture-input-v2/approved-generation-v1/user-approval-next36.json',Path(__file__)]:pins[str(p)]=sha(p)
request['pins']=pins;request['config']={'path':str(config_path),'sha256':sha(config_path)};request['scope']='All14 actual GPU owner/full/extracted source comparisons after approved-input rear fill. Original source domain, front materials, UVs, alpha, geometry and morphs retained. Forty-three atlas texels use short generated RGB continuation; appearance approval separate.'
(OUT/'browser-request.json').write_text(json.dumps(request,indent=2)+'\n');print(OUT,len(pins))
