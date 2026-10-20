from pathlib import Path
import runpy
p=Path(__file__).resolve().parent
runpy.run_path(str(p/'verify_export_foot.py'))
runpy.run_path(str(p/'verify_placement_foot.py'))
