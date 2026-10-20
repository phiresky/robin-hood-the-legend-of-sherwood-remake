from pathlib import Path
import argparse,json,hashlib,subprocess
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';O=L/'fog-v88-authorized-generation-oct20-v1';P=O/'launch-manifest.json';sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
a=argparse.ArgumentParser();a.add_argument('--asset',required=True,choices=['york-fog-door01-applied','york-fog-door02-applied']);a.add_argument('--verify-only',action='store_true');args=a.parse_args();assert sha(P)=='f933f1d1823cd954b455aa216576a7436871b41161f9f229d8de1e13166ed461';d=json.loads(P.read_text());row=next(r for r in d['rows']if r['asset']==args.asset)
for pin in row['pins']+d['code_pins']:assert sha(R/pin['path'])==pin['sha256'],pin['path']
D=R/row['output_directory'];output=D/'generation-short-no-mask-with-lighting-openrouter-with-auxiliary';assert not output.exists(),'Existing attempt must be reconciled; refuse duplicate paid call'
if args.verify_only:print('PASS_EXACT_APPROVED_FOG_V88_INPUTS_NO_CALL');raise SystemExit(0)
with (D/'api-run.log').open('x')as f:
 result=subprocess.run(row['command'],cwd=R,stdout=f,stderr=subprocess.STDOUT)
(D/'api-exit.json').write_text(json.dumps({'exit_code':result.returncode,'manifest_sha256':sha(P),'appearance_approved':False,'requires':'Protected-pixel audit, saved-model bake/review, grouped final appearance decision'},indent=2)+'\n')
raise SystemExit(result.returncode)
