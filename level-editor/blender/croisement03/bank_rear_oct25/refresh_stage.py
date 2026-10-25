"""Refresh only private stage through worktree tool and canonical shared render pool."""
from pathlib import Path
import sys,importlib.util
WT=Path(__file__).resolve().parents[4];sys.path.insert(0,str(WT/'level-editor/refinement'));import render_slots
render_slots.POOL=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots')
p=WT/'level-editor/refinement/blender/lossy_assets.py';spec=importlib.util.spec_from_file_location('c3_private_lossy',p);tool=importlib.util.module_from_spec(spec);spec.loader.exec_module(tool);args=sys.argv[sys.argv.index('--')+1:];root=Path(args[args.index('--root')+1]).resolve();assert (WT/'level-editor/work/active/croisement03/recovery-oct12-v1/bank052-publication-oct25-v1').resolve() in root.parents;assert args[0]=='refresh';tool.main(args)
