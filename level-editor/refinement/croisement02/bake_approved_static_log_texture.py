"""Stage the authorized static wood fill with exact input and geometry guards."""
from pathlib import Path
import argparse,json,hashlib,sys
R=Path(__file__).resolve().parents[3];D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';O=D/'approved-v46-texture-input-oct20-v1';p=argparse.ArgumentParser();p.add_argument('--generated',type=Path,required=True);p.add_argument('--raw',type=Path,required=True);p.add_argument('--output',required=True);p.add_argument('--shared-pool',type=Path,required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();assert sha(D.parent/'approval-receipts/seven-scoped-oct20-v2.json')=='0db9c43cb25f953ae47db7bc86c5146b16eb86b1aea3560f6bae8ef3ca8fbf54';assert sha(O/'experiment/input.png')=='280daac4325a5b1af4413bf430848f8fdbc03522c120c8a205d7a956b3e8be71';sys.path[:0]=[str(R/'level-editor/refinement'),str(R/'level-editor/refinement/blender')];import render_slots
render_slots.acquire(directory=a.shared_pool)
try:
 import bpy
 from bake_reviewed_asset import stage
 bpy.ops.wm.open_mainfile(filepath=str(O/'experiment/approved-model.blend'));bpy.context.preferences.filepaths.save_version=0
 report=stage(O/'experiment/views.json',a.generated,D/a.output,reconciliation_reference=a.raw)
 print(json.dumps({'geometry_verified':report['geometry_verified'],'counts':report['counts']},indent=2))
finally:render_slots.release()
