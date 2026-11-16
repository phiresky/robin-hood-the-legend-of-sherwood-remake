"""Freeze a root-only runtime correction against transferred current source pins."""
import hashlib
import json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
B = ROOT / 'level-editor/work/active/croisement03/recovery-oct12-v1'
TRANSFER = B / 'root-current-clock-source-transfer-oct20-v1'
OUT = B / 'trio-automatic-clock-code-patch-v3'
OUT.mkdir(exist_ok=False)
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
files = []
for name in ['scenery-source-correspondence.ts', 'scenery-source-correspondence.test.ts', 'scenery-layer.ts', 'editor-viewport.ts']:
    relative = Path('level-editor/app/src') / name
    source = ROOT / relative
    old = TRANSFER / relative
    text = source.read_text()
    if name == 'editor-viewport.ts':
        text = old.read_text()
        anchor = '      this.loopStaticReplacements = frozen.static_replacements;'
        assert text.count(anchor) == 1
        text = text.replace(anchor, '      if (!(await this.scenery.bindNativeSourceClocks(frozen.native, resolvedSource.level)) || !current()) return false;\n' + anchor)
        assert text.count('    this.scenery.sourceClocks.clear();') == 1
        text = text.replace('    this.scenery.sourceClocks.clear();', '    this.scenery.clearSourceClocks();')
    target = OUT / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)
    files.append(dict(source=str(target), target=str(relative), before=sha(old) if old.exists() else None, after=sha(target), allow_identical_existing=True))
proofs = [B / 'trio-automatic-clock-correspondence-cpu-v1.json', B / 'trio-clock-code-validation-oct21-v3/result.json', B / 'trio-installed-loader-cpu-oct21-v1.json']
plan = dict(status='ROOT_REVIEW_REQUIRED_RUNTIME_FIX_NOT_BROWSER_PROOF', canonical_root='/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood', files=files, proof_pins=[dict(path=str(p), sha256=sha(p)) for p in proofs], whole_map_complete=False)
(OUT / 'publication-plan.json').write_text(json.dumps(plan, indent=2) + '\n')
print(dict(plan=str(OUT / 'publication-plan.json'), sha256=sha(OUT / 'publication-plan.json'), files=len(files), install_bytes=sum(Path(r['source']).stat().st_size for r in files), backup_bytes=sum((TRANSFER / r['target']).stat().st_size for r in files if r['before'])))
