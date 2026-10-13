"""Freeze a root-only contact-role capture packet without launching a browser."""
from pathlib import Path
import hashlib, json, shutil
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[4]
SCRIPTS = Path(__file__).parent
ACTIVE = ROOT / 'level-editor/work/active/croisement02'
BASE = ACTIVE / 'profile01-current-input-v1'
PACKET = BASE / 'contact-candidate-v5/extraction-browser-v1'
PACKET.mkdir(exist_ok=False)
pins = {}

def pin(path):
    path = path.resolve()
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    pins[str(path)] = digest
    return dict(path=str(path), sha256=digest)

owner = dict(kind='map-animation', index=5, sha256='bb7d7dcd841f0ca5ec52b627d52d2d1185df2eca8988f9e18dd159576ec0708d')
source_path = BASE / 'source-body-review-input-v1/known-source.png'
source = np.array(Image.open(source_path).convert('RGBA'))
pin(source_path)
assert source.shape == (54, 88, 4) and int((source[:, :, 3] > 0).sum()) == 3367
scope = source.copy()
scope[:, :, :3] = 0
scope_path = PACKET / 'scope.png'
Image.fromarray(scope).save(scope_path)
context = ACTIVE / 'full-parent-attachment-context-v1'
native_path = context / 'native-frames.json'
native_frames = json.loads(native_path.read_text())
pin(native_path)
report_path = BASE / 'contact-candidate-v5/temporal-v1/report.json'
frames = json.loads(report_path.read_text())['frames']
pin(report_path)
rows = []
for row in frames:
    frame = row['frame']
    model = pin(Path(row['model']['path']))
    assert model['sha256'] == row['model']['sha256']
    roles_path = Path(row['components']['path'])
    pin(roles_path)
    roles = json.loads(roles_path.read_text())
    roles['owner'] = owner
    component_path = PACKET / f'components-{frame:02}.json'
    component_path.write_text(json.dumps(roles, indent=2) + '\n')
    native = native_frames[frame]
    path = context / native['image']['path']
    assert pin(path)['sha256'] == native['image']['sha256']
    pixels = np.array(Image.open(path).convert('RGBA'))
    rgb = pixels[:, :, :3].astype(np.uint16)
    key = ((rgb[:, :, 0] >> 3) << 11) | ((rgb[:, :, 1] >> 2) << 5) | (rgb[:, :, 2] >> 3)
    pixels[:, :, 3] = ((key != 0x7c0) & (key != 31)) * 255
    canvas = Image.new('RGBA', (1792, 1152))
    canvas.paste(Image.fromarray(pixels), tuple(native['top_left']))
    native_window = PACKET / f'native-{frame:02}.png'
    canvas.crop((115, 115, 203, 169)).save(native_window)
    rows.append(dict(frame=frame, clip_time=row['clip_time'], model=model,
        components=pin(component_path), native=pin(native_window), scope=pin(scope_path)))
background = ROOT / 'level-editor/library/mission-states/croisement02/resources/df7939d17d06ef4a9a930aeefafb8c9571b9bfc5dd982c2b39f4c04b0e2b58d2.png'
pin(background)
background_window = PACKET / 'background-window.png'
Image.open(background).crop((115,115,203,169)).save(background_window)
config = dict(owner=owner, level=pin(ROOT/'level-editor/library/mission-states/croisement02/source/Croisement02.rhp.json'),
    original=pin(BASE/'source-role-components-v1/tree00-source-components.glb'),
    window=dict(x=115, y=115, width=88, height=54), frames=rows,
    background=pin(background_window), scope='All 3367 unchanged initial archer source pixels; never candidate-derived.')
config_path = PACKET / 'config.json'
config_path.write_text(json.dumps(config, indent=2) + '\n')
config_pin = pin(config_path)
old = ACTIVE / 'connected-sprig-candidate-v12/extraction-browser-v6'
for name in ['admit.py', 'exclusive_pool.py']:
    shutil.copyfile(old/name, PACKET/name)
    pin(PACKET/name)
for base in [ROOT/'level-editor/app/src', ROOT/'level-editor/shared/src']:
    for path in base.rglob('*'):
        if path.is_file():
            pin(path)
for name in ['extraction_context_profile01_browser_v1.ts', 'run_extraction_context_browser_v6.mjs', 'extraction_vite_config.mjs', 'check_extraction_profile01_module_closure.mjs', 'prepare_profile01_contact_browser.py']:
    pin(SCRIPTS/name)
pin(ROOT/'level-editor/app/tests/cdp.mjs')
request = dict(status='ROOT_ONLY_PREPARED_NOT_EXECUTED', root=str(ROOT),
    module=str(SCRIPTS/'extraction_context_profile01_browser_v1.ts'), runner=str(SCRIPTS/'run_extraction_context_browser_v6.mjs'),
    config=config_pin, pins=pins,
    authoritative_pool='/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots',
    resource_guards=dict(minimum_available_ram_bytes=6*1024**3, minimum_free_disk_bytes=10*1024**3),
    expected_occurrences=14, expected_captures=59,
    scope='Three GPU depth witnesses plus 14 full/isolated/extracted/original captures. All native full-color discrepancies retained; 80 inherited static wood/background differences per pose currently expected from CPU, never waived. Geometry/rear appearance not approved.')
(PACKET/'browser-request.json').write_text(json.dumps(request, indent=2)+'\n')
print(PACKET, len(pins))
