from pathlib import Path
import sys,argparse,json
R=Path.cwd();sys.path.insert(0,str(R/'level-editor/refinement'));import render_slots
render_slots.acquire(directory='/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots')
sys.path.insert(0,str(R/'level-editor/refinement/blender'));import lossy_assets
p=argparse.ArgumentParser();lossy_assets.add_settings(p);args=p.parse_args(['--no-quantize','--keep-normals','--validate'])
B=Path(__file__).resolve().parent/'publication-v3';root=B/'library/3d-assets/croisement02/croisement02-tree-42';report=lossy_assets.derive('croisement02-tree-42',root/'model.glb',root/'lossy.glb',args,B/'lossy-work-v1');(B/'lossy-summary-v1.json').write_text(json.dumps(report,indent=2)+'\n');print('STATIC_DERIVATION_DONE')
