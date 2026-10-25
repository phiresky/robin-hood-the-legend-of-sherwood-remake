"""Prepare a fresh bank browser packet using the installed placement IDs.

No publication, runtime seal, or browser launch is performed here.
"""
from pathlib import Path
import hashlib
import json
import shutil

ROOT = Path(__file__).resolve().parents[3]
BASE = ROOT / 'level-editor/work/active/croisement03/recovery-oct12-v1/bank-publication-bank-oct24-v1'
SRC = BASE / 'browser-packet-v1'
DST = BASE / 'browser-packet-v2'
sha = lambda path: hashlib.sha256(Path(path).read_bytes()).hexdigest()

assert not DST.exists(), 'Never overwrite a frozen packet'
scene_path = BASE / 'root-transaction/seal/croisement03.rhlos-map.json'
expected = json.loads((BASE / 'root-transaction/installed-expected.json').read_text())
assert sha(scene_path) == expected['map_sha256']
scene = json.loads(scene_path.read_text())
cfg = json.loads((SRC / 'config.json').read_text())
for asset, pin in cfg['assets'].items():
    matches = [p for p in scene['placements'] if p.get('assets') == [asset]]
    assert len(matches) == 1, (asset, matches)
    placement = matches[0]
    assert placement['transform'] == pin['placement'], asset
    pin['placement_id'] = placement['id']

DST.mkdir()
for source in SRC.iterdir():
    if source.is_file():
        shutil.copy2(source, DST / source.name)
for file in DST.iterdir():
    if file.name != 'manifest.json' and file.suffix in {'.js', '.mjs', '.ts', '.tsx', '.html', '.py', '.json'}:
        text = file.read_text()
        file.write_text(text.replace(str(SRC), str(DST)))
(DST / 'config.json').write_text(json.dumps(cfg, indent=2) + '\n')
file = DST / 'check.js'
text = file.read_text()
patches = [
    ('const group=initial.groups.find(g=>g.id===id);', 'const groupId=pin.placement_id;const group=initial.groups.find(g=>g.id===groupId);'),
    ('initial.objects.filter(p=>p.group===id)', 'initial.objects.filter(p=>p.group===groupId)'),
    ('v.groupViews.get(id)?.wrapper', 'v.groupViews.get(groupId)?.wrapper'),
    ("v.bindings.selection()?.id===id", "v.bindings.selection()?.id===groupId"),
    ('e.selection.push({group:id,part:bankPart.id})', 'e.selection.push({asset:id,group:groupId,part:bankPart.id})'),
    ('p.assets.length===1&&p.assets[0]===id&&same(p.transform,pin.placement)', 'p.id===pin.placement_id&&p.assets.length===1&&p.assets[0]===id&&same(p.transform,pin.placement)'),
]
for old, new in patches:
    assert text.count(old) == 1, old
    text = text.replace(old, new)
file.write_text(text)
manifest = json.loads((DST / 'manifest.json').read_text())
pins = {}
for path, digest in manifest['pins'].items():
    if path.startswith(str(SRC) + '/'):
        path = str(DST) + path[len(str(SRC)):]
        digest = sha(path)
    elif '/level-editor/app/src/' in path or '/level-editor/shared/src/' in path or Path(path).name in {'vite.config.ts', 'package.json', 'cdp.mjs', 'tsconfig.base.json', 'pnpm-lock.yaml'}:
        continue
    pins[path] = digest
manifest['pins'] = pins
for key in ('source_membership', 'source_directories', 'sealed_shared'):
    manifest.pop(key, None)
for key, value in list(manifest.items()):
    if isinstance(value, str):
        manifest[key] = value.replace(str(SRC), str(DST))
manifest['runtime_sealed'] = False
manifest['status'] = 'PREPARED_NOT_ADMITTED_ROOT_RUNTIME_SEAL_REQUIRED'
manifest['supersedes'] = {'packet': str(SRC), 'reason': 'Asset IDs and placed group IDs differ. Resolve the unique placement from the exact installed scene; preserve all checks, captures, selection, insertion, save and reload requirements.'}
(DST / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
receipt = {'status': 'PREPARED_NOT_LAUNCHED', 'installed_scene_sha256': sha(scene_path), 'placements': {aid: p['placement_id'] for aid, p in cfg['assets'].items()}, 'patches': len(patches), 'original_check_sha256': sha(SRC / 'check.js'), 'new_check_sha256': sha(DST / 'check.js'), 'manifest_sha256': sha(DST / 'manifest.json')}
(DST / 'placement-fix-receipt.json').write_text(json.dumps(receipt, indent=2) + '\n')
print(json.dumps(receipt))
