"""Create a private finite-end comparison from the recorded geometry probe."""
from pathlib import Path
import argparse,json
R=Path(__file__).resolve().parents[3];D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1'
p=argparse.ArgumentParser();p.add_argument('--tip',type=float,required=True);p.add_argument('--output',required=True);a=p.parse_args()
f=json.loads((D/'source-j-shaft-corrected-v40/fit.json').read_text());rows=json.loads((D/'source-blunt-left-probes-v43/probes.json').read_text());r=next(x for x in rows if x['tip']==a.tip);out=D/a.output;out.mkdir(exist_ok=True);assert not(out/'fit.json').exists()
f['custom_vertices'][15]=r['vertices'];f['left_blunt_end_inference']={'tip_axial_coordinate':a.tip,'source_missing':r['missing'],'source_extra':r['extra'],'scope':'Second solid end plane removes the knife point; finite wood termination is inferred from source silhouette.','limits':['Exact hidden end shape is inferred. No fracture history is asserted.']};f['status']='PRIVATE_BLUNT_LEFT_END_GEOMETRY';(out/'fit.json').write_text(json.dumps(f,indent=2)+'\n')
