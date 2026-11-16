"""Prepare legacy approved archer plan using only transferred live hashes/data for reconciliation."""
from pathlib import Path
import hashlib
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';P=B/'mission-families-oct23-v2/archer02-publication-v1';src=P/'prepare_plan.py';s=src.read_text()
s=s.replace("sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest(); load = lambda p: json.loads(Path(p).read_text())",'''SNAP = LANE / 'canonical-snapshot-oct25-v2'
SNAP_PINS = {r['path']: r['sha256'] for r in json.loads((SNAP/'snapshot.json').read_text())['files']}
def mapped(p):
    p=Path(p)
    if p==FINAL/'retention.json': return SNAP/'retention-root-transfer-oct25.json'
    if p==LIB/'mission-states/index.json': return SNAP/'mission-index.json'
    prefix='.worktrees/c3-recovery-oct19'
    if p.is_relative_to(ROOT/prefix): return LANE.parents[4]/p.relative_to(ROOT/prefix)
    return p
def sha(p):
    p=Path(p)
    if p.is_relative_to(LIB): return SNAP_PINS.get(str(p.relative_to(LIB)))
    return hashlib.sha256(mapped(p).read_bytes()).hexdigest()
def load(p): return json.loads(mapped(p).read_text())
def exists(p):
    p=Path(p)
    return str(p.relative_to(LIB)) in SNAP_PINS if p.is_relative_to(LIB) else p.exists()
''')
s=s.replace('if t.exists():','if exists(t):').replace('not t.exists()','not exists(t)').replace('not (LIB / rel).exists()','not exists(LIB / rel)')
s=s.replace("[ROOT / x['path']", "[mapped(ROOT / x['path'])")
# This prepares the baseline-geometry bound plan; a later explicit texture-only proof rebind is required.
output=P/'prepare_plan_snapshot_oct25.py';assert not output.exists();output.write_text(s);print(output)
exec(compile(s,str(output),'exec'),{'__file__':str(output),'__name__':'__main__'})
